"""Casos de uso de la recepción y el compromiso del gasto (etapa 9). Ver `domain/recepcion.py`.

Quién hace qué, siempre con el expediente recibido en su oficina: Suministro agrega el remito
conformado de cada proveedor, Compras agrega su factura y Contaduría emite el compromiso de
gastos. Cada paso agrega su actuación foliada al expediente y queda en `auditoria.evento`, en la
misma transacción. Remitos y facturas cargados por error se anulan con motivo (queda constancia
sin fojas) mientras no haya compromiso.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.compras.application import servicio as compras
from municipal.modules.compras.domain.reglas import EstadoPedido
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.gasto.application.servicio import (
    EstadoGasto,
    NoExiste,
    Repetido,
    SinPermisoGasto,
    _anotar,
    _Contexto,
    _evento,
    _firma,
    _historial,
    _hoy,
    _referencia,
    _siguiente_numero,
    _tomar,
    configuracion,
)
from municipal.modules.gasto.domain.recepcion import (
    EstadoProveedor,
    Etapa,
    comprobante,
    etapa_actual,
    exigir_importe_autorizado,
    validar_cae,
    validar_numero_factura,
    validar_numero_remito,
    validar_observaciones,
    validar_punto_venta,
    validar_tipo_factura,
)
from municipal.modules.gasto.domain.reglas import (
    ETIQUETA_PASO,
    GastoInvalido,
    Paso,
    leer_importe,
    validar_motivo,
)
from municipal.modules.gasto.infrastructure.models import (
    CompromisoModel,
    DecretoModel,
    FacturaModel,
    LineaCompromisoModel,
    PreventivaModel,
    RemitoModel,
)
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

# --- Lectura -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaProveedor:
    adjudicado: compras.TotalProveedor
    remito: RemitoModel | None
    factura: FacturaModel | None


@dataclass(frozen=True, slots=True)
class AccionesEjecucion:
    remito: bool = False
    anular_remito: bool = False
    factura: bool = False
    anular_factura: bool = False
    compromiso: bool = False


@dataclass(frozen=True, slots=True)
class Ejecucion:
    etapa: Etapa | None  # None mientras no haya decreto
    proveedores: list[FilaProveedor]
    remitos_anulados: list[RemitoModel]
    facturas_anuladas: list[FacturaModel]
    compromiso: CompromisoModel | None
    lineas_compromiso: list[LineaCompromisoModel]
    acciones: AccionesEjecucion


async def _remitos(session: AsyncSession, prev: PreventivaModel) -> list[RemitoModel]:
    return list(
        (
            await session.execute(
                select(RemitoModel)
                .where(RemitoModel.preventiva_id == prev.id)
                .order_by(RemitoModel.creado_en)
            )
        ).scalars()
    )


async def _facturas(session: AsyncSession, prev: PreventivaModel) -> list[FacturaModel]:
    return list(
        (
            await session.execute(
                select(FacturaModel)
                .where(FacturaModel.preventiva_id == prev.id)
                .order_by(FacturaModel.creada_en)
            )
        ).scalars()
    )


async def _compromiso(
    session: AsyncSession, prev: PreventivaModel
) -> tuple[CompromisoModel | None, list[LineaCompromisoModel]]:
    comp = (
        await session.execute(
            select(CompromisoModel).where(CompromisoModel.preventiva_id == prev.id)
        )
    ).scalar_one_or_none()
    if comp is None:
        return None, []
    lineas = list(
        (
            await session.execute(
                select(LineaCompromisoModel)
                .where(LineaCompromisoModel.compromiso_id == comp.id)
                .order_by(LineaCompromisoModel.proveedor_nombre)
            )
        ).scalars()
    )
    return comp, lineas


def _filas(
    adj: compras.Adjudicacion, remitos: list[RemitoModel], facturas: list[FacturaModel]
) -> list[FilaProveedor]:
    rem = {r.proveedor_id: r for r in remitos if not r.anulado}
    fac = {f.proveedor_id: f for f in facturas if not f.anulada}
    return [
        FilaProveedor(t, rem.get(t.proveedor_id), fac.get(t.proveedor_id))
        for t in adj.por_proveedor
    ]


def _etapa(filas: list[FilaProveedor], comp: CompromisoModel | None) -> Etapa:
    return etapa_actual(
        [EstadoProveedor(f.remito is not None, f.factura is not None) for f in filas],
        comp is not None,
    )


async def ejecucion(session: AsyncSession, alcance: Alcance, e: EstadoGasto) -> Ejecucion:
    """Lo que pasó después del decreto. `e` ya controló que el usuario pueda ver el pedido."""
    prev = e.preventiva
    if prev is None or e.decreto is None:
        return Ejecucion(None, [], [], [], None, [], AccionesEjecucion())
    remitos = await _remitos(session, prev)
    facturas = await _facturas(session, prev)
    comp, lineas = await _compromiso(session, prev)
    filas = _filas(e.adjudicacion, remitos, facturas)
    etapa = _etapa(filas, comp)
    oficina, actua = await expedientes.donde_esta(session, alcance, e.expediente.id)
    cfg = await configuracion(session)
    oficina_compras = (await compras.configuracion(session)).oficina_compras
    adjudicado = e.pedido.estado == EstadoPedido.ADJUDICADO
    abierto = actua and adjudicado and comp is None

    def en(oficina_paso: str) -> bool:
        return abierto and oficina == oficina_paso

    acciones = AccionesEjecucion(
        remito=en(cfg.oficina_suministro) and any(f.remito is None for f in filas),
        anular_remito=en(cfg.oficina_suministro)
        and any(f.remito is not None and f.factura is None for f in filas),
        factura=en(oficina_compras)
        and any(f.remito is not None and f.factura is None for f in filas),
        anular_factura=en(oficina_compras) and any(f.factura is not None for f in filas),
        compromiso=en(cfg.oficina_contaduria) and etapa == Etapa.COMPROMISO,
    )
    return Ejecucion(
        etapa,
        filas,
        [r for r in remitos if r.anulado],
        [f for f in facturas if f.anulada],
        comp,
        lineas,
        acciones,
    )


# --- Pasos -------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Paso9:
    ctx: _Contexto
    preventiva: PreventivaModel
    decreto: DecretoModel
    filas: list[FilaProveedor]
    compromiso: CompromisoModel | None


async def _tomar9(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, oficina: str, quien: str
) -> _Paso9:
    """Como `_tomar`, y además exige el decreto y que todavía no haya compromiso."""
    ctx = await _tomar(session, alcance, id_pedido, oficina, quien)
    if ctx.paso != Paso.AUTORIZADO or ctx.preventiva is None:
        raise GastoInvalido(f"Todavía no corresponde este paso: {ETIQUETA_PASO[ctx.paso].lower()}.")
    prev = ctx.preventiva
    _, _, dec = await _historial(session, prev)
    assert dec is not None
    comp, _ = await _compromiso(session, prev)
    filas = _filas(ctx.adjudicacion, await _remitos(session, prev), await _facturas(session, prev))
    if comp is not None:
        raise GastoInvalido(
            f"Contaduría ya emitió el compromiso n.º {comp.numero}/{comp.anio}: "
            "no se puede cambiar."
        )
    return _Paso9(ctx, prev, dec, filas, comp)


def _fila(p: _Paso9, id_proveedor: uuid.UUID) -> FilaProveedor:
    for fila in p.filas:
        if fila.adjudicado.proveedor_id == id_proveedor:
            return fila
    raise GastoInvalido("Elegí uno de los proveedores que autoriza el decreto.")


def _fecha_valida(fecha: date, que: str, desde: date) -> None:
    if fecha > _hoy():
        raise GastoInvalido(f"La fecha {que} no puede ser posterior a hoy.")
    if fecha < desde:
        raise GastoInvalido(
            f"La fecha {que} no puede ser anterior a la preventiva ({formatear_fecha(desde)})."
        )


async def registrar_remito(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_proveedor: uuid.UUID,
    numero: str,
    fecha: date,
    observaciones: str,
    fojas: int,
) -> RemitoModel:
    cfg = await configuracion(session)
    p = await _tomar9(session, alcance, id_pedido, cfg.oficina_suministro, "Suministro")
    fila = _fila(p, id_proveedor)
    if fila.remito is not None:
        raise GastoInvalido(
            f"Ya está el remito de {fila.adjudicado.nombre}: si hay un error, anulalo primero."
        )
    nro = validar_numero_remito(numero)
    obs = validar_observaciones(observaciones)
    _fecha_valida(fecha, "del remito", p.preventiva.fecha)
    rem = RemitoModel(
        id=uuid.uuid4(),
        preventiva_id=p.preventiva.id,
        proveedor_id=id_proveedor,
        proveedor_nombre=fila.adjudicado.nombre[:200],
        numero=nro,
        fecha=fecha,
        observaciones=obs,
        anulado=False,
        motivo_anulacion="",
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(rem)
    cuerpo = (
        f"Recepción de bienes: remito n.º {nro} de {fila.adjudicado.nombre} del "
        f"{formatear_fecha(fecha)}, recibido conforme. Compra autorizada por el decreto "
        f"n.º {p.decreto.numero}/{p.decreto.anio} por {formatear_pesos(fila.adjudicado.total)}."
        + (f"\nObservaciones: {obs}" if obs else "")
    )
    _anotar(session, alcance, p.ctx.expediente, cuerpo, fojas)
    _evento(
        session,
        alcance.actor,
        "gasto.remito",
        "remito",
        str(rem.id),
        {"numero": nro, "proveedor": str(id_proveedor), "pedido": str(id_pedido)},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(f"Ya está el remito de {fila.adjudicado.nombre}.") from exc
    return rem


async def anular_remito(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_remito: uuid.UUID,
    motivo: str,
) -> RemitoModel:
    cfg = await configuracion(session)
    p = await _tomar9(session, alcance, id_pedido, cfg.oficina_suministro, "Suministro")
    rem = await session.get(RemitoModel, id_remito, with_for_update=True)
    if rem is None or rem.preventiva_id != p.preventiva.id or rem.anulado:
        raise NoExiste("El remito no existe o ya está anulado.")
    fila = _fila(p, rem.proveedor_id)
    if fila.factura is not None:
        raise GastoInvalido(
            f"Ya está la factura de {rem.proveedor_nombre}: Compras tiene que anularla primero."
        )
    texto = validar_motivo(motivo)
    rem.anulado = True
    rem.motivo_anulacion = texto
    rem.anulado_por = _firma(alcance.actor)
    rem.anulado_en = ahora_utc()
    _anotar(
        session,
        alcance,
        p.ctx.expediente,
        f"Se anula el remito n.º {rem.numero} de {rem.proveedor_nombre}. Motivo: {texto}",
        0,
        minimo=0,
    )
    _evento(
        session,
        alcance.actor,
        "gasto.remito.anulado",
        "remito",
        str(rem.id),
        {"motivo": texto},
    )
    await session.commit()
    return rem


async def registrar_factura(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_proveedor: uuid.UUID,
    tipo: str,
    punto_venta: int,
    numero: int,
    fecha: date,
    importe: str,
    cae: str,
    fojas: int,
) -> FacturaModel:
    oficina_compras = (await compras.configuracion(session)).oficina_compras
    p = await _tomar9(session, alcance, id_pedido, oficina_compras, "Compras")
    fila = _fila(p, id_proveedor)
    if fila.remito is None:
        raise GastoInvalido(
            f"Falta el remito conformado de {fila.adjudicado.nombre}: lo agrega Suministro."
        )
    if fila.factura is not None:
        raise GastoInvalido(
            f"Ya está la factura de {fila.adjudicado.nombre}: si hay un error, anulala primero."
        )
    t = validar_tipo_factura(tipo)
    pv = validar_punto_venta(punto_venta)
    nro = validar_numero_factura(numero)
    monto = leer_importe(importe, "el importe de la factura")
    exigir_importe_autorizado(fila.adjudicado.nombre, monto, fila.adjudicado.total)
    codigo = validar_cae(cae)
    _fecha_valida(fecha, "de la factura", p.preventiva.fecha)
    fac = FacturaModel(
        id=uuid.uuid4(),
        preventiva_id=p.preventiva.id,
        proveedor_id=id_proveedor,
        proveedor_nombre=fila.adjudicado.nombre[:200],
        tipo=t,
        punto_venta=pv,
        numero=nro,
        fecha=fecha,
        importe=monto,
        cae=codigo,
        anulada=False,
        motivo_anulacion="",
        creada_por=_firma(alcance.actor),
        creada_en=ahora_utc(),
    )
    session.add(fac)
    cuerpo = (
        f"{comprobante(t, pv, nro)} de {fila.adjudicado.nombre} del {formatear_fecha(fecha)} "
        f"por {formatear_pesos(monto)}" + (f" (CAE {codigo})" if codigo else "") + "."
    )
    _anotar(session, alcance, p.ctx.expediente, cuerpo, fojas)
    _evento(
        session,
        alcance.actor,
        "gasto.factura",
        "factura",
        str(fac.id),
        {
            "comprobante": comprobante(t, pv, nro),
            "proveedor": str(id_proveedor),
            "importe": str(monto),
            "pedido": str(id_pedido),
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(
            f"La {comprobante(t, pv, nro)} de {fila.adjudicado.nombre} ya está cargada "
            "en este u otro expediente."
        ) from exc
    return fac


async def anular_factura(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_factura: uuid.UUID,
    motivo: str,
) -> FacturaModel:
    oficina_compras = (await compras.configuracion(session)).oficina_compras
    p = await _tomar9(session, alcance, id_pedido, oficina_compras, "Compras")
    fac = await session.get(FacturaModel, id_factura, with_for_update=True)
    if fac is None or fac.preventiva_id != p.preventiva.id or fac.anulada:
        raise NoExiste("La factura no existe o ya está anulada.")
    texto = validar_motivo(motivo)
    fac.anulada = True
    fac.motivo_anulacion = texto
    fac.anulada_por = _firma(alcance.actor)
    fac.anulada_en = ahora_utc()
    _anotar(
        session,
        alcance,
        p.ctx.expediente,
        f"Se anula la {comprobante(fac.tipo, fac.punto_venta, fac.numero)} de "
        f"{fac.proveedor_nombre}. Motivo: {texto}",
        0,
        minimo=0,
    )
    _evento(
        session,
        alcance.actor,
        "gasto.factura.anulada",
        "factura",
        str(fac.id),
        {"motivo": texto},
    )
    await session.commit()
    return fac


async def emitir_compromiso(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, *, fojas: int
) -> CompromisoModel:
    cfg = await configuracion(session)
    p = await _tomar9(session, alcance, id_pedido, cfg.oficina_contaduria, "Contaduría")
    etapa = _etapa(p.filas, None)
    if etapa != Etapa.COMPROMISO:
        falta = (
            "falta el remito conformado de " if etapa == Etapa.RECEPCION else "falta la factura de "
        )
        nombres = ", ".join(
            f.adjudicado.nombre
            for f in p.filas
            if (f.remito is None if etapa == Etapa.RECEPCION else f.factura is None)
        )
        raise GastoInvalido(f"Todavía no corresponde el compromiso: {falta}{nombres}.")
    facturas = [f.factura for f in p.filas if f.factura is not None]
    total = sum((f.importe for f in facturas), Decimal("0.00"))
    if total != p.preventiva.importe:
        raise GastoInvalido(
            f"Las facturas suman {formatear_pesos(total)} y la preventiva es por "
            f"{formatear_pesos(p.preventiva.importe)}: tienen que coincidir."
        )
    hoy = _hoy()
    numero = await _siguiente_numero(session, "compromiso", hoy.year)
    e = p.ctx.expediente
    detalle = "\n".join(
        f"{f.proveedor_nombre} ({comprobante(f.tipo, f.punto_venta, f.numero)}): "
        f"{formatear_pesos(f.importe)}"
        for f in facturas
    )
    cuerpo = (
        f"Afectación presupuestaria: compromiso de gastos n.º {numero}/{hoy.year} del "
        f"{formatear_fecha(hoy)}. Expediente {identificacion(e.numero, e.letra, e.anio)}, "
        f"{_referencia(p.preventiva)}, decreto n.º {p.decreto.numero}/{p.decreto.anio}. "
        f"De acuerdo con los antecedentes del expediente se imputan definitivamente:\n"
        f"{detalle}\nTotal imputado: {formatear_pesos(total)}."
    )
    comp = CompromisoModel(
        id=uuid.uuid4(),
        anio=hoy.year,
        numero=numero,
        fecha=hoy,
        preventiva_id=p.preventiva.id,
        importe=total,
        texto=cuerpo,
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(comp)
    await session.flush()
    for f in facturas:
        session.add(
            LineaCompromisoModel(
                compromiso_id=comp.id,
                factura_id=f.id,
                proveedor_nombre=f.proveedor_nombre,
                importe=f.importe,
            )
        )
    _anotar(session, alcance, e, cuerpo, fojas)
    _evento(
        session,
        alcance.actor,
        "gasto.compromiso",
        "compromiso",
        str(comp.id),
        {
            "numero": f"{numero}/{hoy.year}",
            "preventiva": str(p.preventiva.id),
            "importe": str(total),
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("El expediente ya tiene compromiso de gastos.") from exc
    return comp


async def etapa_de(session: AsyncSession, prev: PreventivaModel) -> Etapa:
    """Para el listado: la etapa de una preventiva con decreto."""
    adj = await compras.adjudicacion(session, prev.pedido_id)
    comp, _ = await _compromiso(session, prev)
    return _etapa(_filas(adj, await _remitos(session, prev), await _facturas(session, prev)), comp)


__all__ = [
    "AccionesEjecucion",
    "Ejecucion",
    "FilaProveedor",
    "SinPermisoGasto",
    "anular_factura",
    "anular_remito",
    "ejecucion",
    "emitir_compromiso",
    "etapa_de",
    "registrar_factura",
    "registrar_remito",
]
