"""La ficha de una persona o empresa: todo lo que 1908 sabe de ella, en un solo lugar.

Se arma en el momento con lo que hay en cada módulo, por el DNI o el CUIT: liquidaciones y cobros de
la caja, planes de pago e inmuebles de los informes del sistema actual, habilitaciones de comercio,
el registro de proveedores y lo que cargó Rentas (ver `registro`). No copia datos.

Quién: Rentas, sus oficinas de consulta, Comercio y los administradores: el registro es uno solo.
Las cuotas, los planes, las liquidaciones y los pagos se muestran a quien ve la deuda (Comercio, si
un administrador lo habilita). Los trámites de Habilitaciones y la inscripción como proveedor, solo
a quien además puede verlos en su módulo.

Un nombre parecido nunca une dos personas: se muestra como posible y alguien de Rentas confirma que
el inmueble es suyo.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from municipal.config import get_settings
from municipal.modules.bancos.domain.tarjetas import ETIQUETA_CLASE, ClaseTarjeta
from municipal.modules.caja.domain.reglas import ETIQUETA_MEDIO, Medio, numero_recibo
from municipal.modules.caja.infrastructure.models import (
    CobroModel,
    LineaCobroModel,
    LiquidacionCobradaModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.habilitaciones.application import servicio as habilitaciones
from municipal.modules.habilitaciones.domain.reglas import EstadoSolicitud
from municipal.modules.habilitaciones.infrastructure.models import (
    HabilitacionModel,
    SolicitudModel,
)
from municipal.modules.identidad.domain.actor import Permiso
from municipal.modules.proveedores.domain.inscripcion import ETIQUETAS_ESTADO, EstadoInscripcion
from municipal.modules.proveedores.infrastructure.models import ProveedorModel
from municipal.modules.rentas.application.informes import (
    PlanFechado,
    _exigir_ve_registro,
    _inmuebles_al_dia,
    _planes_al_dia,
)
from municipal.modules.rentas.application.liquidaciones import _de_la_persona
from municipal.modules.rentas.application.servicio import NoExiste, _exigir_opera
from municipal.modules.rentas.domain.contribuyente import clave, palabras, se_parecen
from municipal.modules.rentas.domain.informes import TipoInforme
from municipal.modules.rentas.domain.liquidacion import Estado, Objeto, estado, numero_visible
from municipal.modules.rentas.domain.registro import encuadre
from municipal.modules.rentas.infrastructure.models import (
    CambioModel,
    ComercioModel,
    ContribuyenteInmuebleModel,
    ContribuyenteModel,
    InformeCuotaModel,
    InformeInmuebleModel,
    InformeModel,
    InformePlanModel,
    InmuebleModel,
    LiquidacionLineaModel,
    LiquidacionModel,
)
from municipal.shared.domain.tiempo import ahora_utc, fecha_local

MAXIMO = 100  # de cada cosa, lo más nuevo
MAXIMO_PERSONAS = 50
MAXIMO_POSIBLES = 10


def _dia(instante: datetime) -> date:
    return fecha_local(instante, get_settings().municipio_timezone)


# --- Lo que muestra una ficha ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Persona:
    nombre: str
    documento: str


@dataclass(frozen=True, slots=True)
class Tramite:
    """Una liquidación de aranceles (certificados, sellados y demás) y cómo se pagó."""

    id: uuid.UUID
    numero: str
    fecha: date
    aranceles: list[str]
    contribuyente: str
    objeto: str
    objeto_numero: str
    importe: Decimal
    estado: Estado
    recibo: str | None
    pagada_el: date | None
    medio: str


@dataclass(frozen=True, slots=True)
class Renglon:
    concepto: str
    detalle: str
    importe: Decimal


@dataclass(frozen=True, slots=True)
class PagoCaja:
    fecha: date
    recibo: str
    medio: str
    importe: Decimal
    lineas: list[Renglon]


@dataclass(frozen=True, slots=True)
class Inmueble:
    nomenclatura: str
    titular: str
    domicilio: str
    relaciones: list[str]
    confirmado: bool  # se puede quitar
    planes: int
    impagas: int
    cuotas: int | None  # None: no se subió su cuenta corriente
    sin_pago: int
    ultimo_pago: date | None
    categoria: str  # «C», «C PH»; vacía: no está cargada


@dataclass(frozen=True, slots=True)
class Comercio:
    id: uuid.UUID | None  # None: está en Habilitaciones y falta inscribirlo en Rentas
    numero: str | None
    solicitud_id: uuid.UUID | None  # None: no tiene trámite en 1908
    habilitacion_id: uuid.UUID | None
    nombre: str
    rubro: str
    domicilio: str
    estado: str
    encuadre: str  # cómo paga la Tasa Comercial; vacío: falta cargarlo
    desde: date | None
    vence_el: date | None
    baja_el: date | None
    titular: str
    titular_documento: str


@dataclass(frozen=True, slots=True)
class Propietario:
    nombre: str
    documento: str
    comercios: int
    inmuebles: int


@dataclass(frozen=True, slots=True)
class Proveedor:
    id: uuid.UUID
    razon_social: str
    estado: str
    desde: date


@dataclass(frozen=True, slots=True)
class Movimiento:
    fecha: date
    que: str
    detalle: str
    importe: Decimal | None


@dataclass(frozen=True, slots=True)
class Ficha:
    id: uuid.UUID
    documento: str
    nombre: str
    telefonos: list[str]
    correos: list[str]
    inmuebles: list[Inmueble]
    posibles: list[Inmueble]
    planes: list[PlanFechado]
    tramites: list[Tramite]
    pagos: list[PagoCaja]
    comercios: list[Comercio]
    proveedor: Proveedor | None
    movimientos: list[Movimiento]
    puede_confirmar: bool
    ve_deuda: bool


@dataclass(frozen=True, slots=True)
class Duenio:
    id: uuid.UUID
    nombre: str
    documento: str


@dataclass(frozen=True, slots=True)
class DelInmueble:
    """Lo que se agrega a la ficha de un inmueble."""

    titulares: list[Duenio]
    tramites: list[Tramite]
    comercios: list[Comercio]
    puede_confirmar: bool
    ve_deuda: bool


# --- Buscar personas y abrir su ficha ----------------------------------------------------------


def _nombre_o_documento(
    nombre: ColumnElement[str] | InstrumentedAttribute[str],
    documento: InstrumentedAttribute[str],
    texto: str,
) -> ColumnElement[bool]:
    digitos = "".join(c for c in texto if c not in " .-")
    if digitos.isascii() and digitos.isdigit():
        if not 7 <= len(digitos) <= 11:
            return documento == digitos
        return _de_la_persona(documento, digitos)
    return and_(*(nombre.icontains(p, autoescape=True) for p in texto.split()))


async def _ve_comercios(session: AsyncSession, alcance: Alcance) -> bool:
    return (await habilitaciones.acceso(session, alcance)).ve


def _ve_proveedores(alcance: Alcance) -> bool:
    return alcance.actor.puede(Permiso.REVISAR_PROVEEDORES)


async def buscar(session: AsyncSession, alcance: Alcance, texto: str) -> tuple[list[Persona], bool]:
    """Personas y empresas con DNI o CUIT, por su nombre o su documento."""
    await _exigir_ve_registro(session, alcance)
    buscado = " ".join(texto.split())
    if not buscado:
        return [], False
    L, C, P, S, V = (
        LiquidacionModel,
        CobroModel,
        InformePlanModel,
        SolicitudModel,
        ProveedorModel,
    )
    titular = S.titular_apellido + " " + S.titular_nombre
    R = ContribuyenteModel
    # De la que mejor nombra a la persona a la que menos.
    fuentes = [
        select(R.nombre, R.documento).where(
            R.nombre != "",
            or_(
                _nombre_o_documento(R.nombre, R.documento, buscado),
                _nombre_o_documento(R.nombre, R.cuit, buscado),
            ),
        ),
        select(L.contribuyente, L.documento)
        .where(~L.anulada, _nombre_o_documento(L.contribuyente, L.documento, buscado))
        .distinct(),
        select(C.contribuyente, C.documento)
        .where(
            ~C.anulado,
            C.documento != "",
            C.contribuyente != "",
            _nombre_o_documento(C.contribuyente, C.documento, buscado),
        )
        .distinct(),
        select(P.suscriptor, P.documento)
        .where(P.documento != "", _nombre_o_documento(P.suscriptor, P.documento, buscado))
        .distinct(),
    ]
    if await _ve_comercios(session, alcance):
        fuentes.append(
            select(titular, S.dni).where(_nombre_o_documento(titular, S.dni, buscado)).distinct()
        )
    if _ve_proveedores(alcance):
        fuentes.append(
            select(V.razon_social, V.cuit).where(
                _nombre_o_documento(V.razon_social, V.cuit, buscado)
            )
        )
    hallados: dict[str, str] = {}
    for fuente in fuentes:
        for nombre, documento in await session.execute(fuente.limit(MAXIMO_PERSONAS * 4)):
            if 7 <= len(documento) <= 11 and documento.isdigit():
                hallados.setdefault(clave(documento), nombre)
    # Una persona que solo tiene un inmueble confirmado.
    for id_, documento in await session.execute(
        select(ContribuyenteModel.id, ContribuyenteModel.documento).where(
            or_(
                _nombre_o_documento(
                    ContribuyenteModel.documento, ContribuyenteModel.documento, buscado
                ),
                ContribuyenteModel.id.in_(
                    select(ContribuyenteInmuebleModel.contribuyente_id)
                    .join(
                        InformeInmuebleModel,
                        InformeInmuebleModel.nomenclatura
                        == ContribuyenteInmuebleModel.nomenclatura,
                    )
                    .where(
                        *(
                            InformeInmuebleModel.titular.icontains(p, autoescape=True)
                            for p in buscado.split()
                        )
                    )
                ),
            )
        )
    ):
        if documento not in hallados and (nombre := await _nombre_de_inmueble(session, id_)):
            hallados[documento] = nombre
    todos = sorted((Persona(n, d) for d, n in hallados.items()), key=lambda p: p.nombre.upper())
    return todos[:MAXIMO_PERSONAS], len(todos) > MAXIMO_PERSONAS


async def propietarios(
    session: AsyncSession, alcance: Alcance, texto: str
) -> tuple[list[Propietario], bool]:
    """Quienes tienen un comercio. Con texto busca en todo el registro, que es el mismo de Rentas:
    quien todavía no tiene comercio aparece igual, para cargárselo."""
    await _exigir_ve_registro(session, alcance)
    nombres: dict[str, str] = {}
    comercios: dict[str, int] = {}
    C, X, S = ContribuyenteModel, ComercioModel, SolicitudModel
    for nombre, documento, n in await session.execute(
        select(C.nombre, C.documento, func.count())
        .join(X, X.contribuyente_id == C.id)
        .where(X.baja_el.is_(None))
        .group_by(C.id)
    ):
        nombres[documento], comercios[documento] = nombre, n
    if await _ve_comercios(session, alcance):
        titular = S.titular_apellido + " " + S.titular_nombre
        unidos = select(X.solicitud_id).where(X.solicitud_id.is_not(None))
        for nombre, dni, n in await session.execute(
            select(func.max(titular), S.dni, func.count())
            .where(
                S.dni != "",
                S.estado != EstadoSolicitud.RECHAZADA.value,
                S.unificada_en_id.is_(None),
                S.id.not_in(unidos),
            )
            .group_by(S.dni)
        ):
            documento = clave(dni)
            nombres[documento] = nombres.get(documento) or nombre.strip()
            comercios[documento] = comercios.get(documento, 0) + n
    if texto.strip():
        hallados, hay_mas = await buscar(session, alcance, texto)
    else:
        todos = sorted((Persona(n, d) for d, n in nombres.items()), key=lambda p: p.nombre.upper())
        hallados, hay_mas = todos[:MAXIMO_PERSONAS], len(todos) > MAXIMO_PERSONAS
    inmuebles = {
        documento: n
        for documento, n in await session.execute(
            select(C.documento, func.count())
            .join(ContribuyenteInmuebleModel, ContribuyenteInmuebleModel.contribuyente_id == C.id)
            .where(C.documento.in_([p.documento for p in hallados]))
            .group_by(C.documento)
        )
    }
    return [
        Propietario(
            p.nombre,
            p.documento,
            comercios.get(p.documento, 0),
            inmuebles.get(p.documento, 0),
        )
        for p in hallados
    ], hay_mas


async def buscar_comercios(
    session: AsyncSession, alcance: Alcance, texto: str
) -> tuple[list[Comercio], bool]:
    """Todos, o los que tienen cada palabra en su nombre, número, rubro, domicilio o titular."""
    await _exigir_ve_registro(session, alcance)
    X, C, S = ComercioModel, ContribuyenteModel, SolicitudModel
    del_tramite = (
        S.nombre_fantasia,
        S.razon_social,
        S.rubro,
        S.calle,
        S.titular_apellido,
        S.titular_nombre,
    )

    def con(palabra: str, *columnas: InstrumentedAttribute[str]) -> ColumnElement[bool]:
        return or_(*(c.icontains(palabra, autoescape=True) for c in columnas))

    palabras_ = texto.split()
    en_rentas = and_(
        true(), *(con(p, X.nombre, X.rubro, X.domicilio, C.nombre, *del_tramite) for p in palabras_)
    )
    en_habilitaciones = and_(true(), *(con(p, *del_tramite) for p in palabras_))
    numero = "".join(c for c in texto if c not in " .-")
    if numero:
        en_rentas = or_(en_rentas, X.numero == texto.strip())
    if numero.isascii() and numero.isdigit() and 7 <= len(numero) <= 11:
        en_rentas = or_(en_rentas, _de_la_persona(C.documento, numero), C.cuit == numero)
        en_habilitaciones = or_(en_habilitaciones, _de_la_persona(S.dni, numero))
    filas = await _comercios(
        session,
        en_rentas,
        en_habilitaciones if await _ve_comercios(session, alcance) else None,
        MAXIMO + 1,
    )
    filas.sort(key=lambda c: c.nombre.upper())
    return filas[:MAXIMO], len(filas) > MAXIMO


async def _nombre_de_inmueble(session: AsyncSession, id_: uuid.UUID) -> str:
    suyos = select(ContribuyenteInmuebleModel.nomenclatura).where(
        ContribuyenteInmuebleModel.contribuyente_id == id_
    )
    i = (
        await session.execute(
            _inmuebles_al_dia().where(InformeInmuebleModel.nomenclatura.in_(suyos))
        )
    ).first()
    if i is not None:
        return str(i[0].titular)
    p = (
        await session.execute(_planes_al_dia().where(InformePlanModel.nomenclatura.in_(suyos)))
    ).first()
    return "" if p is None else str(p[0].titular)


async def _id_de(session: AsyncSession, documento: str) -> uuid.UUID:
    c = clave(documento)
    await session.execute(
        pg_insert(ContribuyenteModel)
        .values(id=uuid.uuid4(), documento=c, creado_en=ahora_utc())
        .on_conflict_do_nothing(index_elements=[ContribuyenteModel.documento])
    )
    id_ = await session.scalar(
        select(ContribuyenteModel.id).where(ContribuyenteModel.documento == c)
    )
    assert id_ is not None
    return id_


async def abrir(session: AsyncSession, alcance: Alcance, documento: str) -> uuid.UUID:
    """El identificador de su ficha, para que el DNI no vaya en la dirección de la página."""
    await _exigir_ve_registro(session, alcance)
    id_ = await _id_de(session, documento)
    await session.commit()
    return id_


# --- De quién es un inmueble -------------------------------------------------------------------


async def _que_exista(session: AsyncSession, nomenclatura: str) -> None:
    for modelo in (InmuebleModel, InformeInmuebleModel, InformePlanModel):
        if await session.scalar(
            select(modelo.nomenclatura).where(modelo.nomenclatura == nomenclatura).limit(1)
        ):
            return
    raise NoExiste("Esa nomenclatura no está cargada ni en los informes subidos.")


def _anotar_titular(session: AsyncSession, alcance: Alcance, id_: uuid.UUID, que: str) -> None:
    session.add(
        CambioModel(
            id=uuid.uuid4(),
            contribuyente_id=id_,
            en=ahora_utc(),
            por=_firma(alcance.actor),
            que=que,
            campos={},
        )
    )


async def _confirmar(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID, nomenclatura: str
) -> None:
    await _que_exista(session, nomenclatura)
    nuevo = await session.scalar(
        pg_insert(ContribuyenteInmuebleModel)
        .values(
            contribuyente_id=id_,
            nomenclatura=nomenclatura,
            confirmado_por=_firma(alcance.actor),
            confirmado_en=ahora_utc(),
        )
        .on_conflict_do_nothing()
        .returning(ContribuyenteInmuebleModel.nomenclatura)
    )
    if nuevo is not None:
        _evento(session, alcance.actor, "rentas.titular_confirmado", "contribuyente", str(id_), {})
        _anotar_titular(session, alcance, id_, f"Vinculó el inmueble {nomenclatura}")


async def cargar_titular(
    session: AsyncSession, alcance: Alcance, nomenclatura: str, documento: str
) -> uuid.UUID:
    """El DNI o CUIT del titular de un inmueble, que el padrón no trae."""
    await _exigir_opera(session, alcance)
    id_ = await _id_de(session, documento)
    await _confirmar(session, alcance, id_, nomenclatura)
    await session.commit()
    return id_


async def confirmar_inmueble(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID, nomenclatura: str
) -> None:
    await _exigir_opera(session, alcance)
    await _contribuyente(session, id_)
    await _confirmar(session, alcance, id_, nomenclatura)
    await session.commit()


async def quitar_inmueble(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID, nomenclatura: str
) -> None:
    await _exigir_opera(session, alcance)
    quitado = await session.scalar(
        delete(ContribuyenteInmuebleModel)
        .where(
            ContribuyenteInmuebleModel.contribuyente_id == id_,
            ContribuyenteInmuebleModel.nomenclatura == nomenclatura,
        )
        .returning(ContribuyenteInmuebleModel.nomenclatura)
    )
    if quitado is None:
        raise NoExiste("Ese inmueble no estaba confirmado como suyo.")
    _evento(session, alcance.actor, "rentas.titular_quitado", "contribuyente", str(id_), {})
    _anotar_titular(session, alcance, id_, f"Quitó el inmueble {nomenclatura}")
    await session.commit()


async def _contribuyente(session: AsyncSession, id_: uuid.UUID) -> ContribuyenteModel:
    c = await session.get(ContribuyenteModel, id_)
    if c is None:
        raise NoExiste("Esa ficha no existe.")
    return c


# --- Lo de cada módulo -------------------------------------------------------------------------


def _medio(c: CobroModel) -> str:
    etiqueta = ETIQUETA_MEDIO[Medio(c.medio)]
    if c.medio == Medio.TARJETA.value and c.tarjeta_clase:
        clase = ETIQUETA_CLASE[ClaseTarjeta(c.tarjeta_clase)].lower()
        etiqueta = " ".join(f"{etiqueta} de {clase} {c.tarjeta_marca}".split())
    return etiqueta


async def _tramites(session: AsyncSession, filtro: ColumnElement[bool]) -> list[Tramite]:
    filas = (
        await session.execute(
            select(LiquidacionModel, CobroModel)
            .outerjoin(
                LiquidacionCobradaModel,
                LiquidacionCobradaModel.liquidacion_id == LiquidacionModel.id,
            )
            .outerjoin(CobroModel, CobroModel.id == LiquidacionCobradaModel.cobro_id)
            .where(filtro)
            .order_by(LiquidacionModel.anio.desc(), LiquidacionModel.numero.desc())
            .limit(MAXIMO)
        )
    ).all()
    aranceles: dict[uuid.UUID, list[str]] = {x.id: [] for x, _ in filas}
    for id_liq, nombre in await session.execute(
        select(LiquidacionLineaModel.liquidacion_id, LiquidacionLineaModel.nombre)
        .where(LiquidacionLineaModel.liquidacion_id.in_(aranceles))
        .order_by(LiquidacionLineaModel.orden)
    ):
        aranceles[id_liq].append(nombre)
    return [
        Tramite(
            id=x.id,
            numero=numero_visible(x.anio, x.numero),
            fecha=x.fecha,
            aranceles=aranceles[x.id],
            contribuyente=x.contribuyente,
            objeto=x.objeto,
            objeto_numero=x.objeto_numero,
            importe=x.importe,
            estado=estado(
                anulada=x.anulada, cobrada=c is not None, vence_el=x.vence_el, hoy=_hoy()
            ),
            recibo=None if c is None else numero_recibo(c.anio, c.numero),
            pagada_el=None if c is None else c.fecha,
            medio="" if c is None else _medio(c),
        )
        for x, c in filas
    ]


async def _pagos(session: AsyncSession, documento: str) -> tuple[list[PagoCaja], str]:
    """Sus cobros en la caja (también si un arancel suyo lo pagó otro) y su último nombre."""
    propio = _de_la_persona(CobroModel.documento, documento)
    de_sus_aranceles = CobroModel.id.in_(
        select(LiquidacionCobradaModel.cobro_id)
        .join(LiquidacionModel, LiquidacionModel.id == LiquidacionCobradaModel.liquidacion_id)
        .where(_de_la_persona(LiquidacionModel.documento, documento))
    )
    cobros = (
        await session.scalars(
            select(CobroModel)
            .where(~CobroModel.anulado, or_(propio, de_sus_aranceles))
            .order_by(CobroModel.fecha.desc(), CobroModel.anio.desc(), CobroModel.numero.desc())
            .limit(MAXIMO)
        )
    ).all()
    lineas: dict[uuid.UUID, list[Renglon]] = {c.id: [] for c in cobros}
    for x in await session.scalars(
        select(LineaCobroModel)
        .where(LineaCobroModel.cobro_id.in_(lineas))
        .order_by(LineaCobroModel.orden)
    ):
        boleta = f"Boleta n.º {x.boleta_numero}" if x.boleta_numero else ""
        detalle = " · ".join(t for t in (boleta, x.detalle) if t)
        lineas[x.cobro_id].append(Renglon(x.concepto_nombre, detalle, x.importe))
    suyos = [c for c in cobros if c.documento and clave(c.documento) == documento]
    return [
        PagoCaja(c.fecha, numero_recibo(c.anio, c.numero), _medio(c), c.importe, lineas[c.id])
        for c in cobros
    ], next((c.contribuyente for c in suyos if c.contribuyente), "")


def _encuadre(x: ComercioModel, t: ContribuyenteModel) -> str:
    return encuadre(x.modalidad, x.regimen, x.zona, t.condicion_iva, t.categoria_monotributo)


async def _comercios(
    session: AsyncSession,
    en_rentas: ColumnElement[bool],
    en_habilitaciones: ColumnElement[bool] | None,
    limite: int = MAXIMO,
) -> list[Comercio]:
    """Los inscriptos en Rentas y los que tienen trámite en Habilitaciones, cada uno una vez.

    Sin ``en_habilitaciones`` (quien mira no ve ese módulo) van solo los de Rentas."""
    ve = en_habilitaciones is not None
    R = ComercioModel
    inscriptos = (
        await session.execute(
            select(R, SolicitudModel, ContribuyenteModel)
            .join(ContribuyenteModel, ContribuyenteModel.id == R.contribuyente_id)
            .outerjoin(SolicitudModel, SolicitudModel.id == R.solicitud_id)
            .where(
                or_(en_rentas, en_habilitaciones) if en_habilitaciones is not None else en_rentas
            )
            .order_by(R.inicio_el.desc().nulls_last(), R.id)
            .limit(limite)
        )
    ).all()
    salida = [
        Comercio(
            id=x.id,
            numero=x.numero,
            solicitud_id=None,
            habilitacion_id=None,
            nombre=x.nombre if s is None else s.nombre_fantasia or s.razon_social,
            rubro=x.rubro if s is None else s.rubro,
            domicilio=x.domicilio if s is None else f"{s.calle} {s.numero_puerta}".strip(),
            estado="",
            encuadre=_encuadre(x, t),
            desde=x.inicio_el,
            vence_el=None,
            baja_el=x.baja_el,
            titular=t.nombre,
            titular_documento=t.documento,
        )
        for x, s, t in inscriptos
        if s is None or not ve
    ]
    if en_habilitaciones is None:
        return salida
    unidos = {x.solicitud_id: (x, t) for x, s, t in inscriptos if s is not None}
    p = habilitaciones.parametros(await habilitaciones.configuracion(session))
    filas = await session.execute(
        select(SolicitudModel, HabilitacionModel)
        .outerjoin(HabilitacionModel, HabilitacionModel.solicitud_id == SolicitudModel.id)
        .where(
            or_(
                and_(en_habilitaciones, SolicitudModel.unificada_en_id.is_(None)),
                SolicitudModel.id.in_(unidos),
            )
        )
        .order_by(SolicitudModel.presentada_en.desc())
        .limit(limite)
    )
    for s, h in filas:
        inscripto, titular = unidos.get(s.id, (None, None))
        if h is None:
            cual = f"Solicitud: {habilitaciones.etiqueta_solicitud(s.estado).lower()}"
        else:
            cual = habilitaciones.etiqueta_habilitacion(habilitaciones.fila(h, p).estado)
        salida.append(
            Comercio(
                id=None if inscripto is None else inscripto.id,
                numero=None if inscripto is None else inscripto.numero,
                solicitud_id=s.id,
                habilitacion_id=None if h is None else h.id,
                nombre=s.nombre_fantasia or s.razon_social,
                rubro=s.rubro,
                domicilio=f"{s.calle} {s.numero_puerta}".strip(),
                estado=cual,
                encuadre=_encuadre(inscripto, titular) if inscripto and titular else "",
                desde=_dia(s.presentada_en),
                vence_el=None if h is None else h.vence_el,
                baja_el=None if inscripto is None else inscripto.baja_el,
                titular=(titular.nombre if titular else "")
                or f"{s.titular_apellido} {s.titular_nombre}".strip(),
                titular_documento=titular.documento if titular else s.dni,
            )
        )
    return salida


async def _proveedor(session: AsyncSession, documento: str) -> Proveedor | None:
    p = await session.scalar(
        select(ProveedorModel).where(_de_la_persona(ProveedorModel.cuit, documento)).limit(1)
    )
    if p is None:
        return None
    return Proveedor(
        p.id,
        p.razon_social,
        ETIQUETAS_ESTADO[EstadoInscripcion(p.estado)],
        _dia(p.presentada_en),
    )


async def _planes(session: AsyncSession, filtro: ColumnElement[bool]) -> list[PlanFechado]:
    filas = await session.execute(_planes_al_dia().where(filtro))
    return sorted((PlanFechado(p, f) for p, f in filas), key=lambda x: -x.plan.numero)


async def _inmuebles(
    session: AsyncSession,
    relaciones: dict[str, list[str]],
    confirmados: set[str],
    con_deuda: bool,
) -> list[Inmueble]:
    if not relaciones:
        return []
    datos: dict[str, tuple[str, str]] = {}
    categorias: dict[str, str] = {}
    planes: dict[str, list[int]] = {}
    for x in await _planes(session, InformePlanModel.nomenclatura.in_(relaciones)):
        datos.setdefault(x.plan.nomenclatura, (x.plan.titular, x.plan.domicilio))
        if con_deuda:
            planes.setdefault(x.plan.nomenclatura, []).append(x.plan.impagas)
    for i, _ in await session.execute(
        _inmuebles_al_dia().where(InformeInmuebleModel.nomenclatura.in_(relaciones))
    ):
        datos[i.nomenclatura] = (i.titular, i.domicilio)
    for m in await session.scalars(
        select(InmuebleModel).where(InmuebleModel.nomenclatura.in_(relaciones))
    ):
        titular, domicilio = datos.get(m.nomenclatura, ("", ""))
        datos[m.nomenclatura] = (titular, m.domicilio or domicilio)
        if m.categoria:
            ph = " PH" if m.propiedad_horizontal else ""
            categorias[m.nomenclatura] = f"{m.categoria}{ph}"
    cuentas = await _cuentas(session, relaciones) if con_deuda else {}
    salida = []
    for nom, cuales in relaciones.items():
        titular, domicilio = datos.get(nom, ("", ""))
        cuotas, sin_pago, ultimo = cuentas.get(nom, (None, 0, None))
        impagas = planes.get(nom, [])
        salida.append(
            Inmueble(
                nomenclatura=nom,
                titular=titular,
                domicilio=domicilio,
                relaciones=cuales,
                confirmado=nom in confirmados,
                planes=len(impagas),
                impagas=sum(impagas),
                cuotas=cuotas,
                sin_pago=sin_pago,
                ultimo_pago=ultimo,
                categoria=categorias.get(nom, ""),
            )
        )
    return sorted(salida, key=lambda x: (not x.confirmado, x.nomenclatura))


async def _cuentas(
    session: AsyncSession, nomenclaturas: Iterable[str]
) -> dict[str, tuple[int, int, date | None]]:
    """De cada inmueble con cuenta corriente: cuotas, cuántas sin fecha de pago y último pago."""
    ultima = (
        select(InformeInmuebleModel.nomenclatura, InformeModel.id)
        .join(InformeModel, InformeModel.id == InformeInmuebleModel.informe_id)
        .where(
            InformeModel.tipo == TipoInforme.CUENTA.value,
            InformeInmuebleModel.nomenclatura.in_(nomenclaturas),
        )
        .distinct(InformeInmuebleModel.nomenclatura)
        .order_by(
            InformeInmuebleModel.nomenclatura,
            InformeModel.fecha.desc(),
            InformeModel.subido_en.desc(),
        )
        .subquery()
    )
    q = InformeCuotaModel
    filas = await session.execute(
        select(
            ultima.c.nomenclatura,
            func.count(),
            func.count().filter(q.pagada_el.is_(None)),
            func.max(q.pagada_el),
        )
        .join(q, q.informe_id == ultima.c.id)
        .group_by(ultima.c.nomenclatura)
    )
    return {nom: (n, sin, ultimo) for nom, n, sin, ultimo in filas}


async def _posibles(session: AsyncSession, nombre: str, ya: Iterable[str]) -> dict[str, list[str]]:
    """Inmuebles a un nombre parecido, sin titular confirmado. Los decide una persona."""
    buscadas = palabras(nombre)
    if len(buscadas) < 2:
        return {}
    con_titular = select(ContribuyenteInmuebleModel.nomenclatura)
    fuera = set(ya)
    salida: dict[str, list[str]] = {}
    for modelo in (InformeInmuebleModel, InformePlanModel):
        filas = await session.execute(
            select(modelo.nomenclatura, modelo.titular)
            .where(
                or_(*(modelo.titular.icontains(p, autoescape=True) for p in sorted(buscadas))),
                modelo.nomenclatura.not_in(con_titular),
            )
            .distinct()
            .order_by(modelo.nomenclatura)
        )
        for nom, titular in filas:
            if nom not in fuera and se_parecen(nombre, titular):
                salida[nom] = ["Un nombre parecido"]
    return dict(list(salida.items())[:MAXIMO_POSIBLES])


# --- La ficha ----------------------------------------------------------------------------------


def _sin_repetir(valores: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(v for v in valores if v))


async def ficha(session: AsyncSession, alcance: Alcance, id_: uuid.UUID) -> Ficha:
    a = await _exigir_ve_registro(session, alcance)
    c = await _contribuyente(session, id_)
    doc = c.documento
    ve_comercios = await _ve_comercios(session, alcance)
    confirmados = dict(
        (
            await session.execute(
                select(
                    ContribuyenteInmuebleModel.nomenclatura,
                    ContribuyenteInmuebleModel.confirmado_por,
                ).where(ContribuyenteInmuebleModel.contribuyente_id == id_)
            )
        )
        .tuples()
        .all()
    )
    firmados = await _planes(session, _de_la_persona(InformePlanModel.documento, doc))
    tramites = await _tramites(session, _de_la_persona(LiquidacionModel.documento, doc))
    pagos, nombre_en_caja = await _pagos(session, doc)
    comercios = await _comercios(
        session,
        ComercioModel.contribuyente_id == id_,
        _de_la_persona(SolicitudModel.dni, doc) if ve_comercios else None,
    )
    solicitudes = (
        (
            await session.scalars(
                select(SolicitudModel)
                .where(
                    _de_la_persona(SolicitudModel.dni, doc),
                    SolicitudModel.unificada_en_id.is_(None),
                )
                .order_by(SolicitudModel.presentada_en.desc())
            )
        ).all()
        if ve_comercios
        else []
    )
    proveedor = await _proveedor(session, doc) if _ve_proveedores(alcance) else None

    relaciones: dict[str, list[str]] = {
        nom: [f"Titular, lo confirmó {por}"] for nom, por in confirmados.items()
    }
    # Con qué trámite o plan se lo vincula también dice algo de su deuda.
    for p in firmados if a.ve_deuda else []:
        cuales = relaciones.setdefault(p.plan.nomenclatura, [])
        if "Firmó un plan de pago" not in cuales:
            cuales.append("Firmó un plan de pago")
    for t in tramites if a.ve_deuda else []:
        if t.objeto == Objeto.INMUEBLE.value and t.estado is not Estado.ANULADA:
            cuales = relaciones.setdefault(t.objeto_numero, [])
            if "Hizo un trámite" not in cuales:
                cuales.append("Hizo un trámite")
    inmuebles = await _inmuebles(session, relaciones, set(confirmados), a.ve_deuda)

    nombre = next(
        n
        for n in (
            c.nombre,
            next((t.contribuyente for t in tramites if t.estado is not Estado.ANULADA), ""),
            nombre_en_caja,
            next((x.plan.suscriptor for x in firmados), ""),
            next((f"{s.titular_apellido} {s.titular_nombre}".strip() for s in solicitudes), ""),
            "" if proveedor is None else proveedor.razon_social,
            next((x.titular for x in inmuebles if x.confirmado and x.titular), ""),
            "Sin nombre cargado",
        )
        if n
    )
    planes = {x.plan.numero: x for x in firmados}
    if confirmados:
        for x in await _planes(session, InformePlanModel.nomenclatura.in_(confirmados)):
            planes.setdefault(x.plan.numero, x)
    en_orden = sorted(planes.values(), key=lambda x: -x.plan.numero)
    if not a.ve_deuda:
        en_orden, tramites, pagos = [], [], []
    posibles = await _posibles(session, nombre, relaciones)
    return Ficha(
        id=id_,
        documento=doc,
        nombre=nombre,
        telefonos=_sin_repetir(
            [c.celular, c.telefono]
            + [x.plan.telefono for x in firmados]
            + [s.telefono for s in solicitudes]
        ),
        correos=_sin_repetir(
            x.lower()
            for x in [c.correo] + [y.plan.correo for y in firmados] + [s.email for s in solicitudes]
        ),
        inmuebles=inmuebles,
        posibles=await _inmuebles(session, posibles, set(), a.ve_deuda),
        planes=en_orden,
        tramites=tramites,
        pagos=pagos,
        comercios=comercios,
        proveedor=proveedor,
        movimientos=_movimientos(en_orden, tramites, pagos, comercios, proveedor),
        puede_confirmar=a.edita_inmuebles,
        ve_deuda=a.ve_deuda,
    )


def _movimientos(
    planes: Sequence[PlanFechado],
    tramites: Sequence[Tramite],
    pagos: Sequence[PagoCaja],
    comercios: Sequence[Comercio],
    proveedor: Proveedor | None,
) -> list[Movimiento]:
    """Todo junto, de lo más nuevo a lo más viejo."""
    todo = [
        Movimiento(
            x.plan.emitido_el,
            "Plan de pago",
            f"Plan {x.plan.numero}, de {x.plan.cuotas} cuotas",
            None,
        )
        for x in planes
        if x.plan.emitido_el is not None
    ]
    for t in tramites:
        anulada = " (anulada)" if t.estado is Estado.ANULADA else ""
        todo.append(
            Movimiento(
                t.fecha, "Liquidación", f"{t.numero}{anulada}: {', '.join(t.aranceles)}", t.importe
            )
        )
    todo += [
        Movimiento(
            p.fecha,
            "Pago",
            f"Recibo {p.recibo} · {p.medio}: {', '.join(x.concepto for x in p.lineas)}",
            p.importe,
        )
        for p in pagos
    ]
    todo += [
        Movimiento(
            c.desde,
            "Comercio",
            f"Pidió habilitar {c.nombre}" if c.solicitud_id else f"Inicio de {c.nombre}",
            None,
        )
        for c in comercios
        if c.desde is not None
    ]
    if proveedor is not None:
        todo.append(
            Movimiento(proveedor.desde, "Proveedor", "Se anotó en el registro de proveedores", None)
        )
    return sorted(todo, key=lambda m: m.fecha, reverse=True)[:MAXIMO]


async def del_inmueble(session: AsyncSession, alcance: Alcance, nomenclatura: str) -> DelInmueble:
    """De quién es, qué trámites tuvo y qué comercios hay."""
    a = await _exigir_ve_registro(session, alcance)
    duenios = (
        await session.scalars(
            select(ContribuyenteModel)
            .join(
                ContribuyenteInmuebleModel,
                ContribuyenteInmuebleModel.contribuyente_id == ContribuyenteModel.id,
            )
            .where(ContribuyenteInmuebleModel.nomenclatura == nomenclatura)
            .order_by(ContribuyenteInmuebleModel.confirmado_en)
        )
    ).all()
    return DelInmueble(
        titulares=[
            Duenio(d.id, (await ficha(session, alcance, d.id)).nombre, d.documento) for d in duenios
        ],
        tramites=await _tramites(
            session,
            and_(
                LiquidacionModel.objeto == Objeto.INMUEBLE.value,
                LiquidacionModel.objeto_numero == nomenclatura,
            ),
        )
        if a.ve_deuda
        else [],
        comercios=await _comercios(
            session,
            ComercioModel.nomenclatura == nomenclatura,
            SolicitudModel.nomenclatura_catastral == nomenclatura
            if await _ve_comercios(session, alcance)
            else None,
        ),
        puede_confirmar=a.edita_inmuebles,
        ve_deuda=a.ve_deuda,
    )
