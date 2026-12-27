"""Casos de uso de la caja de Tesorería (etapa 13). Ver `domain/reglas.py`.

Quién: abre, cobra, deposita y cierra un integrante de la oficina de Tesorería. Las cajas, los
conceptos de cobro y la numeración de recibos los carga Tesorería o un administrador. Contaduría
y Auditoría consultan. Todo queda en `auditoria.evento`, en la misma transacción.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro as libro_banco
from municipal.modules.bancos.application.tarjetas import en_diario_cobros
from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    Origen,
    Tipo,
    validar_comprobante,
)
from municipal.modules.bancos.domain.tarjetas import (
    leer_clase,
    leer_ramo,
)
from municipal.modules.bancos.infrastructure.models import (
    CobroTarjetaModel,
    ExtractoModel,
    LibroModel,
)
from municipal.modules.caja.domain.boleta import Boleta, BoletaInvalida, leer_codigo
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
    validar_codigo_boleta,
    validar_contribuyente,
    validar_detalle,
    validar_documento,
    validar_nombre_caja,
    validar_nombre_concepto,
    validar_referencia,
    validar_tarjeta,
)
from municipal.modules.caja.infrastructure.models import (
    BoletaCobradaModel,
    CajaModel,
    CobroModel,
    ConceptoModel,
    ConceptoRubroModel,
    DepositoModel,
    LineaCobroModel,
    LiquidacionCobradaModel,
    NumeradorModel,
    PosnetModel,
    SesionModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.gasto.domain.reglas import NUMERO_MAXIMO, GastoInvalido, validar_motivo
from municipal.modules.rentas.application import liquidaciones
from municipal.modules.rentas.domain.catalogo import GRUPOS, GRUPOS_ARANCEL, RentasInvalida
from municipal.modules.rentas.domain.vigencia import fecha_de_trabajo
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
    codigo_boleta: str | None = None,
    ramo: str | None = None,
    importe_boleta: str | None = None,
    rubros: list[str] | None = None,
) -> ConceptoModel:
    """`rubros` en None deja los que tenía."""
    await _exigir_administra(session, alcance)
    try:
        r = leer_ramo(ramo).value if (ramo or "").strip() else None
    except BancoInvalido as exc:
        raise CajaInvalida(str(exc)) from exc
    datos: dict[str, Any] = {
        "nombre": validar_nombre_concepto(nombre),
        "activo": activo,
        "codigo_boleta": validar_codigo_boleta(codigo_boleta),
        "ramo": r,
        "importe_boleta": (
            monto(importe_boleta or "", "el importe fijo de la boleta")
            if (importe_boleta or "").strip()
            else None
        ),
    }
    if id_concepto is None:
        concepto = ConceptoModel(id=uuid.uuid4(), **datos)
        session.add(concepto)
        anterior: dict[str, Any] = {}
    else:
        existente = await session.get(ConceptoModel, id_concepto)
        if existente is None:
            raise NoExiste("El concepto no existe.")
        concepto = existente
        anterior = {
            "nombre": concepto.nombre,
            "activo": concepto.activo,
            "codigo_boleta": concepto.codigo_boleta,
            "ramo": concepto.ramo,
            "importe_boleta": concepto.importe_boleta,
        }
        concepto.nombre = datos["nombre"]
        concepto.activo = activo
        concepto.codigo_boleta = datos["codigo_boleta"]
        concepto.ramo = datos["ramo"]
        concepto.importe_boleta = datos["importe_boleta"]
    concepto.actualizado_en = ahora_utc()
    concepto.actualizado_por = _firma(alcance.actor)
    if rubros is not None:
        anterior["rubros"] = (await rubros_por_concepto(session)).get(concepto.id, [])
        datos["rubros"] = sorted(set(rubros))
        await _guardar_rubros(session, concepto, datos["rubros"])
    _evento(
        session,
        alcance.actor,
        "caja.concepto",
        "concepto",
        str(concepto.id),
        {"anterior": _json(anterior), "nuevo": _json(datos)},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(
            "Ya existe un concepto con ese nombre, con ese código de boleta o con ese importe fijo."
        ) from exc
    return concepto


async def rubros_por_concepto(session: AsyncSession) -> dict[uuid.UUID, list[str]]:
    filas = await session.scalars(select(ConceptoRubroModel).order_by(ConceptoRubroModel.grupo))
    resultado: dict[uuid.UUID, list[str]] = {}
    for f in filas.all():
        resultado.setdefault(f.concepto_id, []).append(f.grupo)
    return resultado


async def _guardar_rubros(
    session: AsyncSession, concepto: ConceptoModel, rubros: list[str]
) -> None:
    """Cada rubro de Rentas se cobra con un solo concepto."""
    if not set(rubros) <= GRUPOS_ARANCEL:
        raise CajaInvalida("Uno de los rubros de Rentas no existe.")
    ocupados = (
        await session.execute(
            select(ConceptoRubroModel.grupo, ConceptoModel.nombre)
            .join(ConceptoModel, ConceptoModel.id == ConceptoRubroModel.concepto_id)
            .where(
                ConceptoRubroModel.grupo.in_(rubros),
                ConceptoRubroModel.concepto_id != concepto.id,
            )
        )
    ).first()
    if ocupados:
        await session.rollback()
        raise Repetido(f"«{GRUPOS[ocupados[0]]}» ya se cobra con el concepto «{ocupados[1]}».")
    await session.flush()
    await session.execute(
        delete(ConceptoRubroModel).where(ConceptoRubroModel.concepto_id == concepto.id)
    )
    session.add_all(ConceptoRubroModel(grupo=g, concepto_id=concepto.id) for g in rubros)


async def listar_posnets(session: AsyncSession) -> list[PosnetModel]:
    return list((await session.execute(select(PosnetModel).order_by(PosnetModel.nombre))).scalars())


async def guardar_posnet(
    session: AsyncSession,
    alcance: Alcance,
    id_posnet: uuid.UUID | None,
    *,
    nombre: str,
    activo: bool,
) -> PosnetModel:
    await _exigir_administra(session, alcance)
    datos: dict[str, Any] = {
        "nombre": _texto_posnet(nombre),
        "activo": activo,
    }
    if id_posnet is None:
        posnet = PosnetModel(id=uuid.uuid4(), **datos)
        session.add(posnet)
        anterior: dict[str, Any] = {}
    else:
        existente = await session.get(PosnetModel, id_posnet)
        if existente is None:
            raise NoExiste("El posnet no existe.")
        posnet = existente
        anterior = {"nombre": posnet.nombre, "activo": posnet.activo}
        posnet.nombre = datos["nombre"]
        posnet.activo = activo
    posnet.actualizado_en = ahora_utc()
    posnet.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "caja.posnet",
        "posnet",
        str(posnet.id),
        {"anterior": anterior, "nuevo": datos},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe un posnet con ese nombre.") from exc
    return posnet


def _texto_posnet(valor: str) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < 2:
        raise CajaInvalida("Escribí el nombre del posnet (por ejemplo, Clover Mini · Fiserv).")
    if len(limpio) > 120:
        raise CajaInvalida("El nombre del posnet no puede superar 120 caracteres.")
    return limpio


@dataclass(frozen=True, slots=True)
class NombresMedios:
    posnets: dict[uuid.UUID, str]
    cuentas: dict[uuid.UUID, str]


async def nombres_medios(session: AsyncSession) -> NombresMedios:
    """Para mostrar el posnet y la cuenta de cada cobro."""
    cuentas = (await session.execute(select(CuentaModel))).scalars()
    return NombresMedios(
        {p.id: p.nombre for p in await listar_posnets(session)},
        {c.id: f"{c.banco} n.º {c.numero}" for c in cuentas},
    )


# --- Boletas de Rentas -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BoletaLeida:
    boleta: Boleta
    importe: Decimal
    vencimiento: Any  # date
    concepto: ConceptoModel | None
    recibo_anterior: str | None  # si ya se cobró en la caja


async def _recibo_de_boleta(session: AsyncSession, numero: str) -> str | None:
    fila = (
        await session.execute(
            select(CobroModel.anio, CobroModel.numero)
            .join(BoletaCobradaModel, BoletaCobradaModel.cobro_id == CobroModel.id)
            .where(BoletaCobradaModel.boleta_numero == numero)
        )
    ).first()
    return None if fila is None else numero_recibo(fila[0], fila[1])


def _json(datos: dict[str, Any]) -> dict[str, Any]:
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in datos.items()}


async def _concepto_de_boleta(session: AsyncSession, b: Boleta) -> ConceptoModel | None:
    """El concepto que se propone. El código de tributo no distingue un sellado de la
    Contribución sobre Inmuebles (los dos traen 03): una boleta de un solo vencimiento cuyo
    importe es el importe fijo de un concepto va con ese concepto; si no, con el del código."""
    if b.vencimiento_2 is None:
        por_importe = (
            await session.execute(
                select(ConceptoModel).where(
                    ConceptoModel.importe_boleta == b.importe_1, ConceptoModel.activo.is_(True)
                )
            )
        ).scalar_one_or_none()
        if por_importe is not None:
            return por_importe
        # Un sellado con el valor de la ordenanza vigente (cambia solo cuando cambia la OTA).
        administrativos = (await _conceptos_de_rubros(session)).get("administrativos")
        if administrativos is not None and b.importe_1 in await liquidaciones.importes_fijos(
            session, "administrativos", fecha_de_trabajo(_hoy())
        ):
            return administrativos
    return (
        await session.execute(
            select(ConceptoModel).where(
                ConceptoModel.codigo_boleta == b.tributo, ConceptoModel.activo.is_(True)
            )
        )
    ).scalar_one_or_none()


async def _conceptos_de_rubros(session: AsyncSession) -> dict[str, ConceptoModel]:
    filas = await session.execute(
        select(ConceptoRubroModel.grupo, ConceptoModel)
        .join(ConceptoModel, ConceptoModel.id == ConceptoRubroModel.concepto_id)
        .where(ConceptoModel.activo.is_(True))
    )
    return {grupo: concepto for grupo, concepto in filas}


@dataclass(frozen=True, slots=True)
class RenglonLiquidacion:
    concepto: ConceptoModel
    detalle: str
    importe: Decimal


@dataclass(frozen=True, slots=True)
class LiquidacionLeida:
    datos: liquidaciones.ParaCobrar
    renglones: list[RenglonLiquidacion]


async def _liquidacion(
    session: AsyncSession, id_liquidacion: uuid.UUID, *, bloquear: bool
) -> LiquidacionLeida:
    try:
        d = await liquidaciones.para_cobrar(session, id_liquidacion, bloquear=bloquear)
    except RentasInvalida as exc:
        raise CajaInvalida(str(exc)) from exc
    de_rubro = await _conceptos_de_rubros(session)
    faltan = [GRUPOS[g] for g, _ in d.por_rubro if g not in de_rubro]
    if faltan:
        raise CajaInvalida(
            "Falta decir con qué concepto se cobra: "
            f"{', '.join(faltan)}. Se elige en Tesorería → Configuración, en el concepto."
        )
    return LiquidacionLeida(
        d,
        [
            RenglonLiquidacion(
                de_rubro[g],
                " · ".join(x for x in (f"Liquidación {d.numero}", GRUPOS[g], d.objeto) if x),
                total,
            )
            for g, total in d.por_rubro
        ],
    )


async def leer_liquidacion(
    session: AsyncSession, alcance: Alcance, numero: str
) -> LiquidacionLeida:
    """Qué se cobra por una liquidación de aranceles de Rentas. No guarda nada."""
    await _exigir_opera(session, alcance)
    try:
        id_liquidacion = await liquidaciones.id_por_numero(session, numero)
    except RentasInvalida as exc:
        raise CajaInvalida(str(exc)) from exc
    return await _liquidacion(session, id_liquidacion, bloquear=False)


async def leer_boleta(session: AsyncSession, alcance: Alcance, codigo: str) -> BoletaLeida:
    """Lo que dice el código de barras y cuánto se cobra hoy. No guarda nada."""
    await _exigir_opera(session, alcance)
    try:
        b = leer_codigo(codigo)
        importe_hoy, vto = b.a_cobrar(_hoy())
    except BoletaInvalida as exc:
        raise CajaInvalida(str(exc)) from exc
    concepto = await _concepto_de_boleta(session, b)
    return BoletaLeida(b, importe_hoy, vto, concepto, await _recibo_de_boleta(session, b.numero))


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
    cobrado_tarjeta: Decimal
    cobrado_transferencia: Decimal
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


def _por_medio(cobros: list[FilaCobro], medio: Medio) -> Decimal:
    return sum(
        (f.cobro.importe for f in cobros if not f.cobro.anulado and f.cobro.medio == medio.value),
        CERO,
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
        _por_medio(cobros, Medio.CHEQUE),
        _por_medio(cobros, Medio.TARJETA),
        _por_medio(cobros, Medio.TRANSFERENCIA),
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
    codigo_barras: str = ""  # si el renglón es una boleta de Rentas leída con el lector


@dataclass(frozen=True, slots=True)
class TarjetaIn:
    clase: str = ""
    marca: str = ""
    cupon: str = ""
    posnet_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class TransferenciaIn:
    cuenta_id: uuid.UUID | None = None
    referencia: str = ""


@dataclass(frozen=True, slots=True)
class _Leida:
    concepto: ConceptoModel
    detalle: str
    importe: Decimal
    boleta: Boleta | None
    vencimiento: Any  # date | None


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
    tarjeta: TarjetaIn | None = None,
    transferencia: TransferenciaIn | None = None,
    ids_liquidaciones: Sequence[uuid.UUID] = (),
) -> CobroModel:
    sesion = await _sesion_abierta(session, alcance, id_sesion)
    if not lineas and not ids_liquidaciones:
        raise CajaInvalida("Agregá al menos un concepto con su importe.")
    hoy = _hoy()
    activos = {
        c.id: c
        for c in (
            await session.execute(select(ConceptoModel).where(ConceptoModel.activo.is_(True)))
        ).scalars()
    }
    leidas: list[_Leida] = []
    boletas: set[str] = set()
    for i, x in enumerate(lineas, start=1):
        concepto = activos.get(x.concepto_id)
        if concepto is None:
            raise CajaInvalida(f"Renglón {i}: elegí un concepto de la lista.")
        detalle = validar_detalle(x.detalle)
        if (x.codigo_barras or "").strip():
            # El importe de una boleta sale del código, no de lo que se escribió.
            try:
                b = leer_codigo(x.codigo_barras)
                importe_hoy, vto = b.a_cobrar(hoy)
            except BoletaInvalida as exc:
                raise CajaInvalida(f"Renglón {i}: {exc}") from exc
            if b.numero in boletas:
                raise CajaInvalida(f"La boleta n.º {b.numero} está dos veces en el cobro.")
            boletas.add(b.numero)
            anterior = await _recibo_de_boleta(session, b.numero)
            if anterior:
                raise Repetido(
                    f"La boleta n.º {b.numero} ya se cobró en la caja (recibo n.º {anterior})."
                )
            texto = b.detalle(vto)
            if detalle:
                texto = validar_detalle(f"{texto} · {detalle}")
            leidas.append(_Leida(concepto, texto, importe_hoy, b, vto))
        else:
            leidas.append(
                _Leida(
                    concepto, detalle, monto(x.importe, f"el importe del renglón {i}"), None, None
                )
            )
    numeros_liquidacion: list[str] = []
    # En orden, para que dos cajas con las mismas liquidaciones no se bloqueen entre sí.
    for id_liquidacion in sorted(set(ids_liquidaciones)):
        liq = await _liquidacion(session, id_liquidacion, bloquear=True)
        numeros_liquidacion.append(liq.datos.numero)
        leidas += [_Leida(r.concepto, r.detalle, r.importe, None, None) for r in liq.renglones]
    if len(leidas) > MAXIMO_LINEAS:
        raise CajaInvalida(f"Un recibo lleva hasta {MAXIMO_LINEAS} conceptos.")
    # Quién paga va siempre (decidido el 24/12/2026: el código de barras no trae el titular).
    # Con boletas de Rentas, también su DNI o CUIT.
    nombre = validar_contribuyente(contribuyente)
    doc = validar_documento(documento)
    if not doc and (numeros_liquidacion or any(x.boleta is not None for x in leidas)):
        raise CajaInvalida("Escribí el DNI o CUIT de quien paga la boleta.")
    m = leer_medio(medio)
    banco, nro = validar_cheque(cheque_banco, cheque_numero) if m == Medio.CHEQUE else ("", "")
    clase = marca = cupon = referencia = ""
    posnet_id: uuid.UUID | None = None
    cuenta_id: uuid.UUID | None = None
    if m == Medio.TARJETA:
        t = tarjeta or TarjetaIn()
        try:
            clase = leer_clase(t.clase).value
        except BancoInvalido as exc:
            raise CajaInvalida(str(exc)) from exc
        marca, cupon = validar_tarjeta(t.marca, t.cupon)
        posnet = await session.get(PosnetModel, t.posnet_id) if t.posnet_id else None
        if posnet is None or not posnet.activo:
            raise CajaInvalida("Elegí el posnet en que se pasó la tarjeta.")
        posnet_id = posnet.id
        sin_ramo = sorted({x.concepto.nombre for x in leidas if not x.concepto.ramo})
        if sin_ramo:
            raise CajaInvalida(
                "Para cobrar con tarjeta, el concepto tiene que tener su ramo (Inmuebles, "
                f"Comercio o Varios) en Tesorería → Configuración. Falta en: {', '.join(sin_ramo)}."
            )
    elif m == Medio.TRANSFERENCIA:
        tr = transferencia or TransferenciaIn()
        cuenta = await session.get(CuentaModel, tr.cuenta_id) if tr.cuenta_id else None
        if cuenta is None or not cuenta.activa:
            raise CajaInvalida("Elegí la cuenta del municipio que recibió la transferencia.")
        cuenta_id = cuenta.id
        referencia = validar_referencia(tr.referencia)
    total = sum((x.importe for x in leidas), CERO)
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
        tarjeta_clase=clase,
        tarjeta_marca=marca,
        tarjeta_cupon=cupon,
        posnet_id=posnet_id,
        transferencia_cuenta_id=cuenta_id,
        transferencia_referencia=referencia,
        importe=total,
        anulado=False,
        motivo_anulacion="",
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(cobro)
    await session.flush()
    recibo = numero_recibo(hoy.year, numero)
    for i, ln in enumerate(leidas, start=1):
        session.add(
            LineaCobroModel(
                id=uuid.uuid4(),
                cobro_id=cobro.id,
                orden=i,
                concepto_id=ln.concepto.id,
                concepto_nombre=ln.concepto.nombre,
                detalle=ln.detalle,
                importe=ln.importe,
                boleta_numero=ln.boleta.numero if ln.boleta else "",
                codigo_barras=ln.boleta.codigo if ln.boleta else "",
                boleta_vencimiento=ln.vencimiento,
            )
        )
        if ln.boleta is not None:
            session.add(BoletaCobradaModel(boleta_numero=ln.boleta.numero, cobro_id=cobro.id))
    session.add_all(
        LiquidacionCobradaModel(liquidacion_id=x, cobro_id=cobro.id) for x in set(ids_liquidaciones)
    )
    if m == Medio.TARJETA:
        # Pasa a Tesorería → Tarjetas (cuenta puente), un cobro por ramo.
        por_ramo: dict[str, Decimal] = {}
        for ln in leidas:
            assert ln.concepto.ramo is not None
            por_ramo[ln.concepto.ramo] = por_ramo.get(ln.concepto.ramo, CERO) + ln.importe
        for ramo, suma in sorted(por_ramo.items()):
            session.add(
                CobroTarjetaModel(
                    id=uuid.uuid4(),
                    fecha=hoy,
                    clase=clase,
                    ramo=ramo,
                    tarjeta=marca,
                    importe=suma,
                    detalle=f"Caja: recibo n.º {recibo}" + (f" · cupón {cupon}" if cupon else ""),
                    caja_cobro_id=cobro.id,
                    anulado=False,
                    motivo_anulacion="",
                    creado_por=_firma(alcance.actor),
                    creado_en=ahora_utc(),
                )
            )
    # El documento de quien paga no va al registro de eventos.
    _evento(
        session,
        alcance.actor,
        "caja.cobro",
        "cobro",
        str(cobro.id),
        {
            "recibo": recibo,
            "importe": str(total),
            "medio": m.value,
            "boletas": sorted(boletas),
            "liquidaciones": numeros_liquidacion,
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(
            "Una de las boletas o liquidaciones se acaba de cobrar en otra caja. "
            "Revisá los recibos del día."
        ) from exc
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
    de_tarjeta = list(
        (
            await session.execute(
                select(CobroTarjetaModel)
                .where(
                    CobroTarjetaModel.caja_cobro_id == cobro.id,
                    CobroTarjetaModel.anulado.is_(False),
                )
                .with_for_update()
            )
        ).scalars()
    )
    if de_tarjeta:
        ya = await en_diario_cobros(session, [x.id for x in de_tarjeta])
        if ya:
            raise CajaInvalida(
                "El cobro con tarjeta ya está en el libro diario "
                f"(asiento n.º {next(iter(ya.values())).numero}): Contaduría tiene que anularlo "
                "primero."
            )
    cobro.anulado = True
    cobro.motivo_anulacion = _motivo(motivo)
    cobro.anulado_por = _firma(alcance.actor)
    cobro.anulado_en = ahora_utc()
    for x in de_tarjeta:
        x.anulado = True
        x.motivo_anulacion = f"Anulado el recibo de caja: {cobro.motivo_anulacion}"
        x.anulado_por = cobro.anulado_por
        x.anulado_en = cobro.anulado_en
    await session.execute(delete(BoletaCobradaModel).where(BoletaCobradaModel.cobro_id == cobro.id))
    await session.execute(
        delete(LiquidacionCobradaModel).where(LiquidacionCobradaModel.cobro_id == cobro.id)
    )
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
