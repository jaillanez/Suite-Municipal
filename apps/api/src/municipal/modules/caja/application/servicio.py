"""Casos de uso de la caja de Tesorería (etapa 13). Ver `domain/reglas.py`.

Quién: abre, cobra, deposita y cierra un integrante de la oficina de Tesorería. Las cajas, los
conceptos de cobro y la numeración de recibos los carga Tesorería o un administrador. Contaduría
y Auditoría consultan. Todo queda en `auditoria.evento`, en la misma transacción.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro as libro_banco
from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    Origen,
    Tipo,
    validar_comprobante,
)
from municipal.modules.bancos.infrastructure.models import ExtractoModel, LibroModel
from municipal.modules.caja.domain.reglas import (
    MAXIMO_LINEAS,
    Arqueo,
    CajaInvalida,
    Medio,
    arqueo,
    exigir_efectivo_disponible,
    leer_medio,
    monto,
    monto_o_cero,
    numero_recibo,
    validar_cheque,
    validar_contribuyente,
    validar_detalle,
    validar_documento,
    validar_nombre_caja,
    validar_nombre_concepto,
)
from municipal.modules.caja.infrastructure.models import (
    CajaModel,
    CobroModel,
    ConceptoModel,
    DepositoModel,
    LineaCobroModel,
    NumeradorModel,
    SesionModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.gasto.domain.reglas import NUMERO_MAXIMO, GastoInvalido, validar_motivo
from municipal.modules.tesoreria.application import servicio as tesoreria
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha


class NoExiste(LookupError):
    pass


class SinPermisoCaja(PermissionError):
    pass


class Repetido(ValueError):
    pass


CERO = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class AccesoCaja:
    ve: bool
    opera: bool
    administra: bool


async def acceso(session: AsyncSession, alcance: Alcance) -> AccesoCaja:
    a = await tesoreria.acceso(session, alcance)
    return AccesoCaja(
        ve=a.administra or a.es_contaduria or a.es_auditoria,
        opera=a.es_tesoreria,
        administra=a.administra,
    )


async def _exigir_ve(session: AsyncSession, alcance: Alcance) -> AccesoCaja:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoCaja("La caja la consultan Tesorería, Contaduría y Auditoría.")
    return a


async def _exigir_opera(session: AsyncSession, alcance: Alcance) -> None:
    if not (await acceso(session, alcance)).opera:
        raise SinPermisoCaja("La caja la opera un integrante de la oficina de Tesorería.")


async def _exigir_administra(session: AsyncSession, alcance: Alcance) -> None:
    if not (await acceso(session, alcance)).administra:
        raise SinPermisoCaja("Esto lo carga Tesorería o un administrador.")


def _motivo(valor: str) -> str:
    try:
        return validar_motivo(valor)
    except GastoInvalido as exc:
        raise CajaInvalida(str(exc)) from exc


# --- Configuración: cajas, conceptos y numeración ----------------------------------------------


async def listar_cajas(session: AsyncSession) -> list[CajaModel]:
    return list((await session.execute(select(CajaModel).order_by(CajaModel.nombre))).scalars())


async def listar_conceptos(session: AsyncSession) -> list[ConceptoModel]:
    return list(
        (await session.execute(select(ConceptoModel).order_by(ConceptoModel.nombre))).scalars()
    )


async def guardar_caja(
    session: AsyncSession, alcance: Alcance, id_caja: uuid.UUID | None, *, nombre: str, activa: bool
) -> CajaModel:
    await _exigir_administra(session, alcance)
    datos: dict[str, Any] = {"nombre": validar_nombre_caja(nombre), "activa": activa}
    if id_caja is None:
        caja = CajaModel(id=uuid.uuid4(), **datos)
        session.add(caja)
        anterior: dict[str, Any] = {}
    else:
        existente = await session.get(CajaModel, id_caja, with_for_update=True)
        if existente is None:
            raise NoExiste("La caja no existe.")
        caja = existente
        if not activa and caja.activa:
            abierta = await session.scalar(
                select(func.count()).where(
                    SesionModel.caja_id == caja.id, SesionModel.cerrada.is_(False)
                )
            )
            if abierta:
                raise CajaInvalida("La caja está abierta: cerrala antes de darla de baja.")
        anterior = {"nombre": caja.nombre, "activa": caja.activa}
        caja.nombre = datos["nombre"]
        caja.activa = activa
    caja.actualizado_en = ahora_utc()
    caja.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "caja.caja",
        "caja",
        str(caja.id),
        {"anterior": anterior, "nueva": datos},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe una caja con ese nombre.") from exc
    return caja


async def guardar_concepto(
    session: AsyncSession,
    alcance: Alcance,
    id_concepto: uuid.UUID | None,
    *,
    nombre: str,
    activo: bool,
) -> ConceptoModel:
    await _exigir_administra(session, alcance)
    datos: dict[str, Any] = {"nombre": validar_nombre_concepto(nombre), "activo": activo}
    if id_concepto is None:
        concepto = ConceptoModel(id=uuid.uuid4(), **datos)
        session.add(concepto)
        anterior: dict[str, Any] = {}
    else:
        existente = await session.get(ConceptoModel, id_concepto)
        if existente is None:
            raise NoExiste("El concepto no existe.")
        concepto = existente
        anterior = {"nombre": concepto.nombre, "activo": concepto.activo}
        concepto.nombre = datos["nombre"]
        concepto.activo = activo
    concepto.actualizado_en = ahora_utc()
    concepto.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "caja.concepto",
        "concepto",
        str(concepto.id),
        {"anterior": anterior, "nuevo": datos},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe un concepto con ese nombre.") from exc
    return concepto


async def proximo_recibo(session: AsyncSession, anio: int) -> int:
    fila = await session.get(NumeradorModel, ("recibo", anio))
    return (fila.ultimo if fila else 0) + 1


async def _siguiente_recibo(session: AsyncSession, anio: int) -> int:
    await session.execute(
        pg_insert(NumeradorModel)
        .values(tipo="recibo", anio=anio, ultimo=0)
        .on_conflict_do_nothing()
    )
    fila = await session.get(
        NumeradorModel, ("recibo", anio), with_for_update=True, populate_existing=True
    )
    assert fila is not None
    fila.ultimo += 1
    if fila.ultimo > NUMERO_MAXIMO:
        raise CajaInvalida("Se agotó la numeración de recibos del año.")
    return fila.ultimo


async def fijar_proximo_recibo(
    session: AsyncSession, alcance: Alcance, *, anio: int, proximo: int
) -> int:
    """Para seguir la numeración de recibos que usa hoy Tesorería."""
    await _exigir_administra(session, alcance)
    if not 2000 <= anio <= 2100:
        raise CajaInvalida("Año no válido.")
    if isinstance(proximo, bool) or not 1 <= proximo <= NUMERO_MAXIMO:
        raise CajaInvalida(f"El próximo número va de 1 a {NUMERO_MAXIMO}.")
    usado = (
        await session.scalar(select(func.max(CobroModel.numero)).where(CobroModel.anio == anio))
        or 0
    )
    if proximo <= usado:
        raise CajaInvalida(
            f"El próximo número tiene que ser mayor que {usado}, el último usado en {anio}."
        )
    await session.execute(
        pg_insert(NumeradorModel)
        .values(tipo="recibo", anio=anio, ultimo=0)
        .on_conflict_do_nothing()
    )
    fila = await session.get(
        NumeradorModel, ("recibo", anio), with_for_update=True, populate_existing=True
    )
    assert fila is not None
    anterior = fila.ultimo + 1
    fila.ultimo = proximo - 1
    _evento(
        session,
        alcance.actor,
        "caja.numeracion",
        "numerador",
        f"recibo/{anio}",
        {"anterior": anterior, "proximo": proximo},
    )
    await session.commit()
    return proximo


# --- Estado de una caja ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaCobro:
    cobro: CobroModel
    lineas: list[LineaCobroModel]


@dataclass(frozen=True, slots=True)
class FilaDeposito:
    deposito: DepositoModel
    cuenta: CuentaModel


@dataclass(frozen=True, slots=True)
class Jornada:
    caja: CajaModel
    sesion: SesionModel
    cobros: list[FilaCobro]
    depositos: list[FilaDeposito]
    arqueo: Arqueo
    cobrado_cheques: Decimal
    por_concepto: list[tuple[str, Decimal]]
    cartera: list[CobroModel]  # cheques de la caja sin depositar (de este u otros días)
    puede_operar: bool


async def _cobros(session: AsyncSession, sesion: SesionModel) -> list[FilaCobro]:
    cobros = list(
        (
            await session.execute(
                select(CobroModel)
                .where(CobroModel.sesion_id == sesion.id)
                .order_by(CobroModel.anio, CobroModel.numero)
            )
        ).scalars()
    )
    lineas = list(
        (
            await session.execute(
                select(LineaCobroModel)
                .where(LineaCobroModel.cobro_id.in_([c.id for c in cobros]))
                .order_by(LineaCobroModel.orden)
            )
        ).scalars()
    )
    return [FilaCobro(c, [x for x in lineas if x.cobro_id == c.id]) for c in cobros]


async def _depositos(session: AsyncSession, sesion: SesionModel) -> list[FilaDeposito]:
    filas = (
        await session.execute(
            select(DepositoModel, CuentaModel)
            .join(CuentaModel, CuentaModel.id == DepositoModel.cuenta_id)
            .where(DepositoModel.sesion_id == sesion.id)
            .order_by(DepositoModel.creado_en)
        )
    ).all()
    return [FilaDeposito(d, c) for d, c in filas]


async def _cartera(session: AsyncSession, id_caja: uuid.UUID) -> list[CobroModel]:
    return list(
        (
            await session.execute(
                select(CobroModel)
                .where(
                    CobroModel.caja_id == id_caja,
                    CobroModel.medio == Medio.CHEQUE.value,
                    CobroModel.anulado.is_(False),
                    CobroModel.deposito_id.is_(None),
                )
                .order_by(CobroModel.fecha, CobroModel.numero)
            )
        ).scalars()
    )


def _arqueo(sesion: SesionModel, cobros: list[FilaCobro], depositos: list[FilaDeposito]) -> Arqueo:
    return arqueo(
        fondo_inicial=sesion.fondo_inicial,
        cobrado_efectivo=sum(
            (
                f.cobro.importe
                for f in cobros
                if not f.cobro.anulado and f.cobro.medio == Medio.EFECTIVO.value
            ),
            CERO,
        ),
        depositado_efectivo=sum(
            (f.deposito.efectivo for f in depositos if not f.deposito.anulado), CERO
        ),
        contado=sesion.efectivo_contado,
    )


async def jornada(session: AsyncSession, alcance: Alcance, id_sesion: uuid.UUID) -> Jornada:
    a = await _exigir_ve(session, alcance)
    sesion = await session.get(SesionModel, id_sesion)
    if sesion is None:
        raise NoExiste("La caja de ese día no existe.")
    caja = await session.get(CajaModel, sesion.caja_id)
    assert caja is not None
    cobros = await _cobros(session, sesion)
    depositos = await _depositos(session, sesion)
    conceptos: dict[str, Decimal] = {}
    for f in cobros:
        if f.cobro.anulado:
            continue
        for x in f.lineas:
            conceptos[x.concepto_nombre] = conceptos.get(x.concepto_nombre, CERO) + x.importe
    return Jornada(
        caja,
        sesion,
        cobros,
        depositos,
        _arqueo(sesion, cobros, depositos),
        sum(
            (
                f.cobro.importe
                for f in cobros
                if not f.cobro.anulado and f.cobro.medio == Medio.CHEQUE.value
            ),
            CERO,
        ),
        sorted(conceptos.items()),
        await _cartera(session, caja.id),
        a.opera and not sesion.cerrada,
    )


@dataclass(frozen=True, slots=True)
class EstadoCaja:
    caja: CajaModel
    abierta: SesionModel | None
    ultima_cerrada: SesionModel | None
    cheques_en_cartera: int


async def cajas(session: AsyncSession, alcance: Alcance) -> list[EstadoCaja]:
    await _exigir_ve(session, alcance)
    salida = []
    for c in await listar_cajas(session):
        abierta = (
            await session.execute(
                select(SesionModel).where(
                    SesionModel.caja_id == c.id, SesionModel.cerrada.is_(False)
                )
            )
        ).scalar_one_or_none()
        ultima = (
            await session.execute(
                select(SesionModel)
                .where(SesionModel.caja_id == c.id, SesionModel.cerrada.is_(True))
                .order_by(SesionModel.fecha.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        salida.append(EstadoCaja(c, abierta, ultima, len(await _cartera(session, c.id))))
    return salida


async def historial(
    session: AsyncSession, alcance: Alcance, *, id_caja: uuid.UUID | None, limite: int = 60
) -> list[tuple[SesionModel, CajaModel, Decimal, int]]:
    """Días de caja, del más nuevo al más viejo, con lo cobrado (sin anulados)."""
    await _exigir_ve(session, alcance)
    cobrado = (
        select(
            CobroModel.sesion_id,
            func.coalesce(func.sum(CobroModel.importe), 0).label("total"),
            func.count().label("cantidad"),
        )
        .where(CobroModel.anulado.is_(False))
        .group_by(CobroModel.sesion_id)
        .subquery()
    )
    consulta = (
        select(SesionModel, CajaModel, cobrado.c.total, cobrado.c.cantidad)
        .join(CajaModel, CajaModel.id == SesionModel.caja_id)
        .outerjoin(cobrado, cobrado.c.sesion_id == SesionModel.id)
        .order_by(SesionModel.fecha.desc(), CajaModel.nombre)
        .limit(limite)
    )
    if id_caja is not None:
        consulta = consulta.where(SesionModel.caja_id == id_caja)
    return [
        (s, c, Decimal(t or 0), int(n or 0))
        for s, c, t, n in (await session.execute(consulta)).all()
    ]


# --- Operación ---------------------------------------------------------------------------------


async def abrir(
    session: AsyncSession,
    alcance: Alcance,
    id_caja: uuid.UUID,
    *,
    fondo_inicial: str,
    motivo: str,
) -> SesionModel:
    await _exigir_opera(session, alcance)
    caja = await session.get(CajaModel, id_caja, with_for_update=True)
    if caja is None:
        raise NoExiste("La caja no existe.")
    if not caja.activa:
        raise CajaInvalida("La caja está dada de baja.")
    hoy = _hoy()
    abierta = (
        await session.execute(
            select(SesionModel).where(
                SesionModel.caja_id == caja.id, SesionModel.cerrada.is_(False)
            )
        )
    ).scalar_one_or_none()
    if abierta is not None:
        raise CajaInvalida(
            f"La caja ya está abierta (del {formatear_fecha(abierta.fecha)}): cerrala primero."
        )
    fondo = monto_o_cero(fondo_inicial, "el efectivo de apertura")
    ultima = (
        await session.execute(
            select(SesionModel)
            .where(SesionModel.caja_id == caja.id, SesionModel.cerrada.is_(True))
            .order_by(SesionModel.fecha.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    m = ""
    if (
        ultima is not None
        and ultima.efectivo_contado is not None
        and fondo != ultima.efectivo_contado
    ):
        try:
            m = validar_motivo(motivo)
        except GastoInvalido as exc:
            raise CajaInvalida(
                f"Al cerrar la vez anterior quedaron {formatear_pesos(ultima.efectivo_contado)}"
                " en la caja: si abrís con otro importe, escribí el motivo."
            ) from exc
    sesion = SesionModel(
        id=uuid.uuid4(),
        caja_id=caja.id,
        fecha=hoy,
        fondo_inicial=fondo,
        motivo_fondo=m,
        abierta_por=_firma(alcance.actor),
        abierta_en=ahora_utc(),
        cerrada=False,
        motivo_diferencia="",
    )
    session.add(sesion)
    _evento(
        session,
        alcance.actor,
        "caja.apertura",
        "sesion",
        str(sesion.id),
        {"caja": str(caja.id), "fecha": str(hoy), "fondo_inicial": str(fondo)},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("La caja ya se abrió y se cerró hoy: se vuelve a abrir mañana.") from exc
    return sesion


async def _sesion_abierta(
    session: AsyncSession, alcance: Alcance, id_sesion: uuid.UUID
) -> SesionModel:
    await _exigir_opera(session, alcance)
    sesion = await session.get(SesionModel, id_sesion, with_for_update=True, populate_existing=True)
    if sesion is None:
        raise NoExiste("La caja de ese día no existe.")
    if sesion.cerrada:
        raise CajaInvalida("La caja de ese día ya está cerrada: no se modifica.")
    return sesion


@dataclass(frozen=True, slots=True)
class LineaIn:
    concepto_id: uuid.UUID
    detalle: str
    importe: str


async def cobrar(
    session: AsyncSession,
    alcance: Alcance,
    id_sesion: uuid.UUID,
    *,
    contribuyente: str,
    documento: str,
    medio: str,
    cheque_banco: str,
    cheque_numero: str,
    lineas: list[LineaIn],
) -> CobroModel:
    sesion = await _sesion_abierta(session, alcance, id_sesion)
    if not lineas:
        raise CajaInvalida("Agregá al menos un concepto con su importe.")
    if len(lineas) > MAXIMO_LINEAS:
        raise CajaInvalida(f"Un recibo lleva hasta {MAXIMO_LINEAS} conceptos.")
    nombre = validar_contribuyente(contribuyente)
    doc = validar_documento(documento)
    m = leer_medio(medio)
    banco, nro = validar_cheque(cheque_banco, cheque_numero) if m == Medio.CHEQUE else ("", "")
    activos = {
        c.id: c
        for c in (
            await session.execute(select(ConceptoModel).where(ConceptoModel.activo.is_(True)))
        ).scalars()
    }
    leidas: list[tuple[ConceptoModel, str, Decimal]] = []
    for i, x in enumerate(lineas, start=1):
        concepto = activos.get(x.concepto_id)
        if concepto is None:
            raise CajaInvalida(f"Renglón {i}: elegí un concepto de la lista.")
        leidas.append(
            (concepto, validar_detalle(x.detalle), monto(x.importe, f"el importe del renglón {i}"))
        )
    total = sum((x[2] for x in leidas), CERO)
    hoy = _hoy()
    numero = await _siguiente_recibo(session, hoy.year)
    cobro = CobroModel(
        id=uuid.uuid4(),
        sesion_id=sesion.id,
        caja_id=sesion.caja_id,
        anio=hoy.year,
        numero=numero,
        fecha=hoy,
        contribuyente=nombre,
        documento=doc,
        medio=m.value,
        cheque_banco=banco,
        cheque_numero=nro,
        importe=total,
        anulado=False,
        motivo_anulacion="",
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(cobro)
    await session.flush()
    for i, (concepto, detalle, importe) in enumerate(leidas, start=1):
        session.add(
            LineaCobroModel(
                id=uuid.uuid4(),
                cobro_id=cobro.id,
                orden=i,
                concepto_id=concepto.id,
                concepto_nombre=concepto.nombre,
                detalle=detalle,
                importe=importe,
            )
        )
    # El documento de quien paga no va al registro de eventos.
    _evento(
        session,
        alcance.actor,
        "caja.cobro",
        "cobro",
        str(cobro.id),
        {"recibo": numero_recibo(hoy.year, numero), "importe": str(total), "medio": m.value},
    )
    await session.commit()
    return cobro


async def anular_cobro(
    session: AsyncSession,
    alcance: Alcance,
    id_sesion: uuid.UUID,
    id_cobro: uuid.UUID,
    *,
    motivo: str,
) -> CobroModel:
    sesion = await _sesion_abierta(session, alcance, id_sesion)
    cobro = await session.get(CobroModel, id_cobro, with_for_update=True)
    if cobro is None or cobro.sesion_id != sesion.id:
        raise NoExiste("El cobro no existe en la caja de este día.")
    if cobro.anulado:
        raise CajaInvalida("El cobro ya está anulado.")
    if cobro.deposito_id is not None:
        raise CajaInvalida("El cheque ya se depositó: primero anulá el depósito.")
    cobro.anulado = True
    cobro.motivo_anulacion = _motivo(motivo)
    cobro.anulado_por = _firma(alcance.actor)
    cobro.anulado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "caja.cobro.anulado",
        "cobro",
        str(cobro.id),
        {"recibo": numero_recibo(cobro.anio, cobro.numero), "motivo": cobro.motivo_anulacion},
    )
    await session.commit()
    return cobro


async def depositar(
    session: AsyncSession,
    alcance: Alcance,
    id_sesion: uuid.UUID,
    *,
    id_cuenta: uuid.UUID,
    comprobante: str,
    efectivo: str,
    cheques: list[uuid.UUID],
) -> DepositoModel:
    sesion = await _sesion_abierta(session, alcance, id_sesion)
    cuenta = await session.get(CuentaModel, id_cuenta)
    if cuenta is None or not cuenta.activa:
        raise CajaInvalida("Elegí la cuenta del municipio donde se deposita.")
    libro = await session.get(LibroModel, cuenta.id)
    if libro is None:
        raise CajaInvalida(
            "La cuenta todavía no tiene abierto su libro banco: cargá su saldo inicial en "
            "Tesorería → Bancos."
        )
    hoy = _hoy()
    cerrada = await session.scalar(
        select(func.max(ExtractoModel.hasta)).where(
            ExtractoModel.cuenta_id == cuenta.id, ExtractoModel.cerrado.is_(True)
        )
    )
    if hoy < libro.fecha_inicio or (cerrada is not None and hoy <= cerrada):
        raise CajaInvalida("La cuenta ya está conciliada para hoy: elegí otra cuenta.")
    try:
        nro = validar_comprobante(comprobante)
    except BancoInvalido as exc:
        raise CajaInvalida(str(exc)) from exc
    if not nro:
        raise CajaInvalida("Escribí el número de la boleta de depósito.")
    efe = monto_o_cero(efectivo, "el efectivo a depositar")
    cobros = await _cobros(session, sesion)
    depositos = await _depositos(session, sesion)
    exigir_efectivo_disponible(_arqueo(sesion, cobros, depositos).esperado, efe)
    cartera = {c.id: c for c in await _cartera(session, sesion.caja_id)}
    elegidos = []
    for i in dict.fromkeys(cheques):
        c = cartera.get(i)
        if c is None:
            raise CajaInvalida("Uno de los cheques ya no está en la caja: recargá la página.")
        elegidos.append(c)
    total_cheques = sum((c.importe for c in elegidos), CERO)
    total = efe + total_cheques
    if total <= 0:
        raise CajaInvalida("Indicá el efectivo o elegí al menos un cheque para depositar.")
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    dep = DepositoModel(
        id=uuid.uuid4(),
        sesion_id=sesion.id,
        cuenta_id=cuenta.id,
        fecha=hoy,
        comprobante=nro,
        efectivo=efe,
        cheques=total_cheques,
        importe=total,
        anulado=False,
        motivo_anulacion="",
        creado_por=firma,
        creado_en=ahora,
    )
    session.add(dep)
    await session.flush()
    for c in elegidos:
        c.deposito_id = dep.id
    caja = await session.get(CajaModel, sesion.caja_id)
    assert caja is not None
    session.add(
        libro_banco.nuevo(
            cuenta_id=cuenta.id,
            fecha=hoy,
            tipo=Tipo.DEPOSITO,
            importe=total,
            concepto=f"Depósito de {caja.nombre} del {formatear_fecha(hoy)}"
            + (f" ({len(elegidos)} cheque(s))" if elegidos else ""),
            comprobante=nro,
            origen=Origen.CAJA,
            firma=firma,
            ahora=ahora,
            deposito_id=dep.id,
        )
    )
    _evento(
        session,
        alcance.actor,
        "caja.deposito",
        "deposito",
        str(dep.id),
        {
            "cuenta": str(cuenta.id),
            "efectivo": str(efe),
            "cheques": str(total_cheques),
            "cantidad_cheques": len(elegidos),
        },
    )
    await session.commit()
    return dep


async def anular_deposito(
    session: AsyncSession,
    alcance: Alcance,
    id_sesion: uuid.UUID,
    id_deposito: uuid.UUID,
    *,
    motivo: str,
) -> DepositoModel:
    """Mientras la caja del día está abierta. Los cheques vuelven a la cartera."""
    sesion = await _sesion_abierta(session, alcance, id_sesion)
    dep = await session.get(DepositoModel, id_deposito, with_for_update=True)
    if dep is None or dep.sesion_id != sesion.id:
        raise NoExiste("El depósito no existe en la caja de este día.")
    if dep.anulado:
        raise CajaInvalida("El depósito ya está anulado.")
    m = _motivo(motivo)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    mov = await libro_banco.de_deposito(session, dep.id)
    if mov is not None and not mov.anulado:
        try:
            await libro_banco.anular(session, mov, motivo=m, firma=firma, ahora=ahora)
        except libro_banco.MovimientoConciliado as exc:
            raise CajaInvalida(str(exc)) from exc
    dep.anulado = True
    dep.motivo_anulacion = m
    dep.anulado_por = firma
    dep.anulado_en = ahora
    for c in (
        await session.execute(select(CobroModel).where(CobroModel.deposito_id == dep.id))
    ).scalars():
        c.deposito_id = None
    _evento(
        session,
        alcance.actor,
        "caja.deposito.anulado",
        "deposito",
        str(dep.id),
        {"motivo": m},
    )
    await session.commit()
    return dep


async def cerrar(
    session: AsyncSession,
    alcance: Alcance,
    id_sesion: uuid.UUID,
    *,
    efectivo_contado: str,
    motivo: str,
) -> SesionModel:
    sesion = await _sesion_abierta(session, alcance, id_sesion)
    contado = monto_o_cero(efectivo_contado, "el efectivo contado")
    a = _arqueo(sesion, await _cobros(session, sesion), await _depositos(session, sesion))
    diferencia = contado - a.esperado
    m = ""
    if diferencia != 0:
        try:
            m = validar_motivo(motivo)
        except GastoInvalido as exc:
            que = "sobran" if diferencia > 0 else "faltan"
            raise CajaInvalida(
                f"Según el sistema tiene que haber {formatear_pesos(a.esperado)}: {que} "
                f"{formatear_pesos(abs(diferencia))}. Volvé a contar o escribí el motivo."
            ) from exc
    sesion.cerrada = True
    sesion.efectivo_esperado = a.esperado
    sesion.efectivo_contado = contado
    sesion.diferencia = diferencia
    sesion.motivo_diferencia = m
    sesion.cerrada_por = _firma(alcance.actor)
    sesion.cerrada_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "caja.cierre",
        "sesion",
        str(sesion.id),
        {
            "esperado": str(a.esperado),
            "contado": str(contado),
            "diferencia": str(diferencia),
        },
    )
    await session.commit()
    return sesion


@dataclass(frozen=True, slots=True)
class Recibo:
    cobro: CobroModel
    lineas: list[LineaCobroModel]
    caja: CajaModel


async def recibo(session: AsyncSession, alcance: Alcance, id_cobro: uuid.UUID) -> Recibo:
    await _exigir_ve(session, alcance)
    cobro = await session.get(CobroModel, id_cobro)
    if cobro is None:
        raise NoExiste("El recibo no existe.")
    caja = await session.get(CajaModel, cobro.caja_id)
    assert caja is not None
    lineas = list(
        (
            await session.execute(
                select(LineaCobroModel)
                .where(LineaCobroModel.cobro_id == cobro.id)
                .order_by(LineaCobroModel.orden)
            )
        ).scalars()
    )
    return Recibo(cobro, lineas, caja)
