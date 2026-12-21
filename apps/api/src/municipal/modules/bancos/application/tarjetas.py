"""Cobros con tarjeta, liquidaciones de la procesadora y saldo de la cuenta puente.

Ver `domain/tarjetas.py`. Quién: carga la oficina de Tesorería; consulta quien ve Bancos. El
asiento del cobro lo pasa Contaduría al libro diario (ver `contabilidad/application/diario.py`);
el de la acreditación sale del movimiento del libro banco que tiene vinculadas las liquidaciones.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application.contable import (
    _guardados,
    _liquidaciones_de,
    nombre_banco,
)
from municipal.modules.bancos.application.servicio import (
    CERO,
    NoExiste,
    _motivo,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.asientos import Asiento, CuentaContable
from municipal.modules.bancos.domain.colectores import CLASE_DE_DESTINO, Destino
from municipal.modules.bancos.domain.reglas import BancoInvalido, Tipo, leer_importe
from municipal.modules.bancos.domain.tarjetas import (
    ETIQUETA_CLASE,
    ETIQUETA_RAMO,
    ClaseTarjeta,
    FilaPuente,
    Ramo,
    asiento_cobro,
    aviso_acreditacion,
    leer_clase,
    leer_liquidacion,
    leer_ramo,
    resumen_puente,
    validar_detalle,
    validar_fechas,
    validar_numero,
    validar_tarjeta,
)
from municipal.modules.bancos.infrastructure.models import (
    CobroTarjetaModel,
    LiquidacionTarjetaModel,
    MovimientoModel,
    ParteMovimientoModel,
    RendicionColectorModel,
)
from municipal.modules.contabilidad.infrastructure.models import AsientoModel
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.tiempo import ahora_utc

MAXIMO_DIAS = 366


def _rango(desde: date, hasta: date) -> None:
    if hasta < desde:
        raise BancoInvalido("La fecha «hasta» no puede ser anterior a «desde».")
    if (hasta - desde).days > MAXIMO_DIAS:
        raise BancoInvalido("El período no puede superar un año.")


async def _en_diario_movimiento(session: AsyncSession, id_mov: uuid.UUID) -> int | None:
    numero: int | None = await session.scalar(
        select(AsientoModel.numero).where(
            AsientoModel.movimiento_id == id_mov, AsientoModel.anulado.is_(False)
        )
    )
    return numero


async def en_diario_cobros(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, AsientoModel]:
    """El asiento vigente de cada cobro con tarjeta que ya pasó al diario."""
    if not ids:
        return {}
    return {
        a.cobro_tarjeta_id: a
        for a in (
            await session.execute(
                select(AsientoModel).where(
                    AsientoModel.cobro_tarjeta_id.in_(ids), AsientoModel.anulado.is_(False)
                )
            )
        ).scalars()
        if a.cobro_tarjeta_id is not None
    }


# --- Cobros del día ----------------------------------------------------------------------------


async def registrar_cobro(
    session: AsyncSession,
    alcance: Alcance,
    *,
    fecha: date,
    clase: str,
    ramo: str,
    tarjeta: str,
    importe: str,
    detalle: str = "",
) -> CobroTarjetaModel:
    await exigir_opera(session, alcance)
    if fecha > _hoy():
        raise BancoInvalido("La fecha del cobro no puede ser posterior a hoy.")
    c = CobroTarjetaModel(
        id=uuid.uuid4(),
        fecha=fecha,
        clase=leer_clase(clase).value,
        ramo=leer_ramo(ramo).value,
        tarjeta=validar_tarjeta(tarjeta),
        importe=leer_importe(importe),
        detalle=validar_detalle(detalle),
        anulado=False,
        motivo_anulacion="",
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(c)
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.cobro_tarjeta",
        "cobro_tarjeta",
        str(c.id),
        {
            "fecha": fecha.isoformat(),
            "clase": c.clase,
            "ramo": c.ramo,
            "tarjeta": c.tarjeta,
            "importe": str(c.importe),
        },
    )
    await session.commit()
    return c


async def anular_cobro(
    session: AsyncSession, alcance: Alcance, id_cobro: uuid.UUID, *, motivo: str
) -> CobroTarjetaModel:
    await exigir_opera(session, alcance)
    c = await session.get(CobroTarjetaModel, id_cobro, with_for_update=True)
    if c is None:
        raise NoExiste("El cobro no existe.")
    if c.anulado:
        raise BancoInvalido("El cobro ya está anulado.")
    if c.caja_cobro_id is not None:
        raise BancoInvalido(
            "Este cobro sale de un recibo de la caja: se anula anulando el recibo en la caja."
        )
    ya = await en_diario_cobros(session, [c.id])
    if ya:
        raise BancoInvalido(
            f"El asiento de este cobro ya está en el libro diario (n.º {ya[c.id].numero}): "
            "Contaduría tiene que anularlo primero."
        )
    m = _motivo(motivo)
    c.anulado = True
    c.motivo_anulacion = m
    c.anulado_por = _firma(alcance.actor)
    c.anulado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "bancos.cobro_tarjeta.anulado",
        "cobro_tarjeta",
        str(c.id),
        {"motivo": m, "importe": str(c.importe)},
    )
    await session.commit()
    return c


# --- Liquidaciones -----------------------------------------------------------------------------


async def _cuenta_activa(session: AsyncSession, id_cuenta: str | None) -> CuentaModel:
    try:
        c = await session.get(CuentaModel, uuid.UUID((id_cuenta or "").strip()))
    except ValueError:
        c = None
    if c is None:
        raise BancoInvalido("Elegí la cuenta bancaria donde acredita la liquidación.")
    if not c.activa:
        raise BancoInvalido("La cuenta bancaria está dada de baja.")
    return c


async def registrar_liquidacion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    numero: str,
    tarjeta: str,
    clase: str,
    fecha_operacion: date,
    fecha_pago: date,
    cuenta: str,
    bruto: str,
    arancel: str,
    iva: str,
    otros: str,
    neto: str,
) -> LiquidacionTarjetaModel:
    await exigir_opera(session, alcance)
    nro = validar_numero(numero)
    marca = validar_tarjeta(tarjeta)
    cl = leer_clase(clase)
    validar_fechas(fecha_operacion, fecha_pago, _hoy())
    c = await _cuenta_activa(session, cuenta)
    liq = leer_liquidacion(bruto, arancel, iva, otros, neto)
    repetida = await session.scalar(
        select(LiquidacionTarjetaModel.id).where(
            func.lower(LiquidacionTarjetaModel.tarjeta) == marca.lower(),
            LiquidacionTarjetaModel.clase == cl.value,
            LiquidacionTarjetaModel.numero == nro,
            LiquidacionTarjetaModel.anulado.is_(False),
        )
    )
    if repetida is not None:
        raise BancoInvalido(
            f"Ya está cargada la liquidación n.º {nro} de {marca} {ETIQUETA_CLASE[cl].lower()}."
        )
    x = LiquidacionTarjetaModel(
        id=uuid.uuid4(),
        numero=nro,
        tarjeta=marca,
        clase=cl.value,
        fecha_operacion=fecha_operacion,
        fecha_pago=fecha_pago,
        cuenta_id=c.id,
        bruto=liq.bruto,
        arancel=liq.arancel,
        iva=liq.iva,
        otros=liq.otros,
        neto=liq.neto,
        movimiento_id=None,
        anulado=False,
        motivo_anulacion="",
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(x)
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.liquidacion_tarjeta",
        "liquidacion_tarjeta",
        str(x.id),
        {
            "numero": nro,
            "tarjeta": marca,
            "clase": cl.value,
            "fecha_operacion": fecha_operacion.isoformat(),
            "fecha_pago": fecha_pago.isoformat(),
            "bruto": str(liq.bruto),
            "neto": str(liq.neto),
        },
    )
    await session.commit()
    return x


async def _liquidacion(session: AsyncSession, id_liq: uuid.UUID) -> LiquidacionTarjetaModel:
    x = await session.get(LiquidacionTarjetaModel, id_liq, with_for_update=True)
    if x is None:
        raise NoExiste("La liquidación no existe.")
    if x.anulado:
        raise BancoInvalido("La liquidación está anulada.")
    return x


async def _recalcular_bruto(session: AsyncSession, mov: MovimientoModel) -> None:
    """El bruto del movimiento es el de sus liquidaciones si su neto cierra con lo acreditado."""
    liqs = list(
        (
            await session.execute(
                select(LiquidacionTarjetaModel).where(
                    LiquidacionTarjetaModel.movimiento_id == mov.id
                )
            )
        ).scalars()
    )
    neto = sum((x.neto for x in liqs), CERO)
    mov.bruto = sum((x.bruto for x in liqs), CERO) if liqs and neto == mov.importe else None


async def vincular(
    session: AsyncSession,
    alcance: Alcance,
    id_liquidacion: uuid.UUID,
    id_movimiento: uuid.UUID | None,
) -> LiquidacionTarjetaModel:
    """Vincula la liquidación con la acreditación del libro banco (None = desvincular).

    La acreditación es una recaudación por canal vigente de la misma cuenta, con fecha igual o
    posterior a la de operación, y cuyo asiento todavía no pasó al diario.
    """
    await exigir_opera(session, alcance)
    x = await _liquidacion(session, id_liquidacion)
    anterior = x.movimiento_id
    if anterior == id_movimiento:
        return x
    for id_mov in (anterior, id_movimiento):
        if id_mov is None:
            continue
        numero = await _en_diario_movimiento(session, id_mov)
        if numero is not None:
            raise BancoInvalido(
                f"El asiento de esa acreditación ya está en el libro diario (n.º {numero}): "
                "Contaduría tiene que anularlo primero."
            )
    nuevo: MovimientoModel | None = None
    if id_movimiento is not None:
        nuevo = await session.get(MovimientoModel, id_movimiento, with_for_update=True)
        if nuevo is None:
            raise NoExiste("El movimiento no existe.")
        if nuevo.anulado:
            raise BancoInvalido("El movimiento está anulado.")
        if nuevo.tipo != Tipo.RECAUDACION.value:
            raise BancoInvalido("Elegí una acreditación registrada como recaudación por canal.")
        if nuevo.cuenta_id != x.cuenta_id:
            raise BancoInvalido("La acreditación es de otra cuenta bancaria.")
        if nuevo.fecha < x.fecha_operacion:
            raise BancoInvalido("La acreditación es anterior a la fecha de operación.")
        if await session.scalar(
            select(ParteMovimientoModel.parte_id).where(
                ParteMovimientoModel.movimiento_id == id_movimiento
            )
        ):
            raise BancoInvalido("La acreditación está confirmada en un parte de transferencias.")
    x.movimiento_id = id_movimiento
    await session.flush()
    if anterior is not None:
        viejo = await session.get(MovimientoModel, anterior, with_for_update=True)
        if viejo is not None:
            await _recalcular_bruto(session, viejo)
    if nuevo is not None:
        await _recalcular_bruto(session, nuevo)
    _evento(
        session,
        alcance.actor,
        "bancos.liquidacion_tarjeta.vinculo",
        "liquidacion_tarjeta",
        str(x.id),
        {
            "anterior": str(anterior) if anterior else None,
            "movimiento": str(id_movimiento) if id_movimiento else None,
        },
    )
    await session.commit()
    return x


async def anular_liquidacion(
    session: AsyncSession, alcance: Alcance, id_liquidacion: uuid.UUID, *, motivo: str
) -> LiquidacionTarjetaModel:
    await exigir_opera(session, alcance)
    x = await _liquidacion(session, id_liquidacion)
    if x.movimiento_id is not None:
        raise BancoInvalido("Primero desvinculá la liquidación de su acreditación.")
    m = _motivo(motivo)
    x.anulado = True
    x.motivo_anulacion = m
    x.anulado_por = _firma(alcance.actor)
    x.anulado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "bancos.liquidacion_tarjeta.anulada",
        "liquidacion_tarjeta",
        str(x.id),
        {"motivo": m, "numero": x.numero},
    )
    await session.commit()
    return x


liquidaciones_de = _liquidaciones_de


# --- Pantalla: período ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CobroLeido:
    cobro: CobroTarjetaModel
    asiento: Asiento
    en_diario: AsientoModel | None


@dataclass(frozen=True, slots=True)
class LiquidacionLeida:
    liquidacion: LiquidacionTarjetaModel
    banco: str
    acreditacion: MovimientoModel | None
    aviso: str  # el neto de las liquidaciones de su acreditación no cierra


@dataclass(frozen=True, slots=True)
class Acreditable:
    """Recaudación del libro banco a la que se puede vincular una liquidación."""

    movimiento: MovimientoModel
    banco: str
    vinculado: Decimal  # neto de las liquidaciones que ya tiene


@dataclass(frozen=True, slots=True)
class Tarjetas:
    desde: date
    hasta: date
    cobros: list[CobroLeido]
    liquidaciones: list[LiquidacionLeida]
    puente: list[FilaPuente]
    pendiente_anterior: dict[ClaseTarjeta, Decimal]  # cobrado − liquidado antes de «desde»
    pendiente: dict[ClaseTarjeta, Decimal]  # al cierre de «hasta»
    sin_acreditar: list[LiquidacionLeida]  # de cualquier fecha, sin acreditación vinculada
    acreditables: list[Acreditable]
    cuentas: list[CuentaModel]  # activas, para cargar liquidaciones
    faltan: list[str]  # vínculos contables que faltan
    puede_operar: bool


async def _sumas_antes(session: AsyncSession, desde: date) -> dict[ClaseTarjeta, Decimal]:
    salida = {c: CERO for c in ClaseTarjeta}
    for clase, total in (
        await session.execute(
            select(CobroTarjetaModel.clase, func.sum(CobroTarjetaModel.importe))
            .where(CobroTarjetaModel.anulado.is_(False), CobroTarjetaModel.fecha < desde)
            .group_by(CobroTarjetaModel.clase)
        )
    ).tuples():
        salida[ClaseTarjeta(clase)] += total or CERO
    for destino, total in (
        await session.execute(
            select(RendicionColectorModel.destino, func.sum(RendicionColectorModel.importe))
            .where(
                RendicionColectorModel.anulado.is_(False),
                RendicionColectorModel.fecha < desde,
                RendicionColectorModel.destino.in_([d.value for d in CLASE_DE_DESTINO]),
            )
            .group_by(RendicionColectorModel.destino)
        )
    ).tuples():
        salida[CLASE_DE_DESTINO[Destino(destino)]] += total or CERO
    for clase, total in (
        await session.execute(
            select(LiquidacionTarjetaModel.clase, func.sum(LiquidacionTarjetaModel.bruto))
            .where(
                LiquidacionTarjetaModel.anulado.is_(False),
                LiquidacionTarjetaModel.fecha_operacion < desde,
            )
            .group_by(LiquidacionTarjetaModel.clase)
        )
    ).tuples():
        salida[ClaseTarjeta(clase)] -= total or CERO
    return salida


async def tarjetas(session: AsyncSession, alcance: Alcance, desde: date, hasta: date) -> Tarjetas:
    a = await exigir_ve(session, alcance)
    _rango(desde, hasta)
    guardados = await _guardados(session)
    vinc = {k: CuentaContable(c.codigo, c.nombre, c.id) for k, c in guardados.items()}
    bancos = {c.id: c for c in (await session.execute(select(CuentaModel))).scalars()}
    cobros = list(
        (
            await session.execute(
                select(CobroTarjetaModel)
                .where(
                    CobroTarjetaModel.fecha >= desde,
                    CobroTarjetaModel.fecha <= hasta,
                )
                .order_by(CobroTarjetaModel.fecha, CobroTarjetaModel.creado_en)
            )
        ).scalars()
    )
    ya = await en_diario_cobros(session, [c.id for c in cobros])
    faltan: list[str] = []
    leidos: list[CobroLeido] = []
    for c in cobros:
        asiento = asiento_cobro(
            vinc, clase=ClaseTarjeta(c.clase), ramo=Ramo(c.ramo), importe=c.importe
        )
        if not c.anulado:
            for f in asiento.faltan:
                if f not in faltan:
                    faltan.append(f)
        leidos.append(CobroLeido(c, asiento, ya.get(c.id)))

    del_periodo = list(
        (
            await session.execute(
                select(LiquidacionTarjetaModel)
                .where(
                    LiquidacionTarjetaModel.fecha_pago >= desde,
                    LiquidacionTarjetaModel.fecha_pago <= hasta,
                )
                .order_by(LiquidacionTarjetaModel.fecha_pago, LiquidacionTarjetaModel.creado_en)
            )
        ).scalars()
    )
    sueltas = list(
        (
            await session.execute(
                select(LiquidacionTarjetaModel)
                .where(
                    LiquidacionTarjetaModel.anulado.is_(False),
                    LiquidacionTarjetaModel.movimiento_id.is_(None),
                )
                .order_by(LiquidacionTarjetaModel.fecha_pago, LiquidacionTarjetaModel.creado_en)
            )
        ).scalars()
    )
    ids_mov = {x.movimiento_id for x in del_periodo if x.movimiento_id is not None}
    movs = (
        {
            m.id: m
            for m in (
                await session.execute(
                    select(MovimientoModel).where(MovimientoModel.id.in_(ids_mov))
                )
            ).scalars()
        }
        if ids_mov
        else {}
    )
    por_mov = await liquidaciones_de(session, list(ids_mov))

    def _leer(x: LiquidacionTarjetaModel) -> LiquidacionLeida:
        mov = movs.get(x.movimiento_id) if x.movimiento_id else None
        aviso = aviso_acreditacion(mov.importe, por_mov.get(mov.id, [])) if mov else ""
        b = bancos.get(x.cuenta_id)
        return LiquidacionLeida(x, nombre_banco(b) if b else "", mov, aviso)

    # Acreditaciones posibles: recaudaciones vigentes de las cuentas donde hay liquidaciones
    # sueltas, desde la operación más vieja, que no pasaron al diario.
    acreditables: list[Acreditable] = []
    if sueltas:
        cuentas_sueltas = {x.cuenta_id for x in sueltas}
        primera = min(x.fecha_operacion for x in sueltas)
        en_diario = select(AsientoModel.movimiento_id).where(
            AsientoModel.movimiento_id.is_not(None), AsientoModel.anulado.is_(False)
        )
        candidatos = list(
            (
                await session.execute(
                    select(MovimientoModel)
                    .where(
                        MovimientoModel.tipo == Tipo.RECAUDACION.value,
                        MovimientoModel.anulado.is_(False),
                        MovimientoModel.cuenta_id.in_(cuentas_sueltas),
                        MovimientoModel.fecha >= primera,
                        MovimientoModel.id.not_in(en_diario),
                    )
                    .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
                    .limit(500)
                )
            ).scalars()
        )
        ya_vinc = await liquidaciones_de(session, [m.id for m in candidatos])
        for m in candidatos:
            b = bancos.get(m.cuenta_id)
            vinculado = sum((x.neto for x in ya_vinc.get(m.id, [])), CERO)
            if vinculado >= m.importe:
                continue  # ya está completa
            acreditables.append(Acreditable(m, nombre_banco(b) if b else "", vinculado))

    ops = list(
        (
            await session.execute(
                select(
                    LiquidacionTarjetaModel.fecha_operacion,
                    LiquidacionTarjetaModel.clase,
                    LiquidacionTarjetaModel.bruto,
                ).where(
                    LiquidacionTarjetaModel.anulado.is_(False),
                    LiquidacionTarjetaModel.fecha_operacion >= desde,
                    LiquidacionTarjetaModel.fecha_operacion <= hasta,
                )
            )
        ).tuples()
    )
    de_colectores = (
        await session.execute(
            select(
                RendicionColectorModel.fecha,
                RendicionColectorModel.destino,
                RendicionColectorModel.importe,
            ).where(
                RendicionColectorModel.anulado.is_(False),
                RendicionColectorModel.fecha >= desde,
                RendicionColectorModel.fecha <= hasta,
                RendicionColectorModel.destino.in_([d.value for d in CLASE_DE_DESTINO]),
            )
        )
    ).tuples()
    puente = resumen_puente(
        [(c.fecha, ClaseTarjeta(c.clase), c.importe) for c in cobros if not c.anulado]
        + [(f, CLASE_DE_DESTINO[Destino(d)], imp) for f, d, imp in de_colectores],
        [(f, ClaseTarjeta(c), b) for f, c, b in ops],
    )
    anterior = await _sumas_antes(session, desde)
    pendiente = dict(anterior)
    for fila in puente:
        pendiente[fila.clase] += fila.diferencia
    activas = sorted((c for c in bancos.values() if c.activa), key=lambda c: (c.banco, c.numero))
    return Tarjetas(
        desde,
        hasta,
        leidos,
        [_leer(x) for x in del_periodo],
        puente,
        anterior,
        pendiente,
        [_leer(x) for x in sueltas],
        acreditables,
        activas,
        faltan,
        a.opera,
    )


def describir_cobro(c: CobroTarjetaModel) -> str:
    clase = ETIQUETA_CLASE[ClaseTarjeta(c.clase)].lower()
    partes = [f"Cobro con tarjeta de {clase}", c.tarjeta, ETIQUETA_RAMO[Ramo(c.ramo)]]
    if c.detalle:
        partes.append(c.detalle)
    return " · ".join(partes)[:300]


async def cobros_para_diario(
    session: AsyncSession, desde: date, hasta: date
) -> list[tuple[CobroTarjetaModel, Asiento]]:
    """Cobros vigentes del período con su asiento propuesto (sin controlar permisos)."""
    guardados = await _guardados(session)
    vinc = {k: CuentaContable(c.codigo, c.nombre, c.id) for k, c in guardados.items()}
    cobros = (
        await session.execute(
            select(CobroTarjetaModel)
            .where(
                CobroTarjetaModel.anulado.is_(False),
                CobroTarjetaModel.fecha >= desde,
                CobroTarjetaModel.fecha <= hasta,
            )
            .order_by(CobroTarjetaModel.fecha, CobroTarjetaModel.creado_en)
        )
    ).scalars()
    return [
        (
            c,
            asiento_cobro(vinc, clase=ClaseTarjeta(c.clase), ramo=Ramo(c.ramo), importe=c.importe),
        )
        for c in cobros
    ]
