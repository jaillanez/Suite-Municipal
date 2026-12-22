"""Casos de uso de la orden de compra, la recepción y el compromiso del gasto. Ver
`domain/recepcion.py` y `domain/orden_compra.py`.

Quién hace qué, siempre con el expediente recibido en su oficina: Compras hace la orden de compra
de cada proveedor, Suministro agrega el remito conformado de cada entrega, Compras agrega la
factura que la cubre y Contaduría emite el compromiso de gastos de lo facturado. Con entregas en
partes el ciclo se repite, sin esperar a que llegue todo. Cada paso agrega su actuación foliada al
expediente y queda en `auditoria.evento`, en la misma transacción. Lo cargado por error se anula
con motivo (queda constancia sin fojas) mientras no haya un paso posterior.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.compras.application import servicio as compras
from municipal.modules.compras.domain.reglas import EstadoPedido, importe_linea
from municipal.modules.configuracion.application import servicio as parametros
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.expedientes.infrastructure.models import OficinaModel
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
    estado,
)
from municipal.modules.gasto.domain.orden_compra import (
    CERO,
    EstadoOrden,
    Facturado,
    Modalidad,
    Recibido,
    Renglon,
    cantidad_texto,
    controlar_factura,
    cronograma,
    estado_orden,
    leer_cantidad,
    leer_precio,
    por_mes,
    validar_condicion,
    validar_entrega,
)
from municipal.modules.gasto.domain.pdf_orden_compra import (
    OrdenCompraPdf,
    RenglonOrden,
    orden_compra_en_pdf,
)
from municipal.modules.gasto.domain.recepcion import (
    ETIQUETA_ETAPA,
    EstadoProveedor,
    Etapa,
    comprobante,
    etapa_actual,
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
    LineaFacturaModel,
    LineaOrdenCompraModel,
    LineaRemitoModel,
    OrdenCompraModel,
    PreventivaModel,
    RemitoModel,
    VencimientoOrdenModel,
)
from municipal.modules.proveedores.domain.cuit import formatear_cuit
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

# --- Lectura -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaRenglon:
    modelo: LineaOrdenCompraModel
    renglon: Renglon
    rechazada: Decimal  # en total, en las entregas vigentes


@dataclass(frozen=True, slots=True)
class Entrega:
    remito: RemitoModel
    lineas: list[LineaRemitoModel]


@dataclass(frozen=True, slots=True)
class FilaFactura:
    factura: FacturaModel
    lineas: list[LineaFacturaModel]
    compromiso: CompromisoModel | None


@dataclass(frozen=True, slots=True)
class FilaOrden:
    modelo: OrdenCompraModel
    estado: EstadoOrden
    renglones: list[FilaRenglon]
    vencimientos: list[tuple[VencimientoOrdenModel, RemitoModel | None]]
    entregas: list[Entrega]
    facturas: list[FilaFactura]

    @property
    def sin_facturar(self) -> list[Entrega]:
        return [e for e in self.entregas if e.remito.factura_id is None]

    @property
    def espera_entrega(self) -> bool:
        return self.estado in (EstadoOrden.PENDIENTE, EstadoOrden.PARCIAL)

    @property
    def por_linea(self) -> dict[uuid.UUID, Renglon]:
        return {f.modelo.id: f.renglon for f in self.renglones}


@dataclass(frozen=True, slots=True)
class Sugerido:
    """Condiciones para precargar la orden: las del presupuesto ganador y las del pedido."""

    plazo_entrega: str
    lugar_entrega: str
    forma_pago: str


@dataclass(frozen=True, slots=True)
class FilaProveedor:
    adjudicado: compras.TotalProveedor
    orden: FilaOrden | None
    sugerido: Sugerido


@dataclass(frozen=True, slots=True)
class AccionesEjecucion:
    orden_compra: bool = False
    anular_orden_compra: bool = False
    cerrar_orden_compra: bool = False
    remito: bool = False
    anular_remito: bool = False
    factura: bool = False
    anular_factura: bool = False
    compromiso: bool = False


@dataclass(frozen=True, slots=True)
class Ejecucion:
    etapa: Etapa | None = None  # None mientras no haya decreto
    proveedores: list[FilaProveedor] = field(default_factory=list)
    ordenes_anuladas: list[OrdenCompraModel] = field(default_factory=list)
    remitos_anulados: list[RemitoModel] = field(default_factory=list)
    facturas_anuladas: list[FacturaModel] = field(default_factory=list)
    compromisos: list[tuple[CompromisoModel, list[LineaCompromisoModel]]] = field(
        default_factory=list
    )
    a_comprometer: Decimal = Decimal("0.00")
    acciones: AccionesEjecucion = AccionesEjecucion()


@dataclass(slots=True)
class _Cargado:
    filas: list[FilaProveedor]
    ordenes: list[OrdenCompraModel]
    remitos: list[RemitoModel]
    facturas: list[FacturaModel]
    compromisos: list[tuple[CompromisoModel, list[LineaCompromisoModel]]]

    @property
    def vigentes(self) -> list[FilaOrden]:
        return [f.orden for f in self.filas if f.orden is not None]

    @property
    def sin_comprometer(self) -> list[FacturaModel]:
        return [f.factura for o in self.vigentes for f in o.facturas if f.compromiso is None]

    @property
    def etapa(self) -> Etapa:
        return etapa_actual([_estado(f.orden) for f in self.filas], bool(self.compromisos))


def _estado(o: FilaOrden | None) -> EstadoProveedor:
    if o is None:
        return EstadoProveedor(False)
    return EstadoProveedor(
        True,
        falta_recibir=o.espera_entrega,
        sin_facturar=bool(o.sin_facturar),
        sin_comprometer=any(f.compromiso is None for f in o.facturas),
    )


async def _lista(session: AsyncSession, modelo: Any, condicion: Any, *orden: Any) -> list[Any]:
    return list((await session.execute(select(modelo).where(condicion).order_by(*orden))).scalars())


async def _cargar(
    session: AsyncSession, prev: PreventivaModel, adj: compras.Adjudicacion
) -> _Cargado:
    ordenes: list[OrdenCompraModel] = await _lista(
        session,
        OrdenCompraModel,
        OrdenCompraModel.preventiva_id == prev.id,
        OrdenCompraModel.creada_en,
    )
    ids = [o.id for o in ordenes if not o.anulada]
    lineas: list[LineaOrdenCompraModel] = await _lista(
        session,
        LineaOrdenCompraModel,
        LineaOrdenCompraModel.orden_id.in_(ids),
        LineaOrdenCompraModel.orden,
    )
    vencimientos: list[VencimientoOrdenModel] = await _lista(
        session,
        VencimientoOrdenModel,
        VencimientoOrdenModel.orden_id.in_(ids),
        VencimientoOrdenModel.numero,
    )
    remitos: list[RemitoModel] = await _lista(
        session, RemitoModel, RemitoModel.preventiva_id == prev.id, RemitoModel.creado_en
    )
    facturas: list[FacturaModel] = await _lista(
        session, FacturaModel, FacturaModel.preventiva_id == prev.id, FacturaModel.creada_en
    )
    de_remito: defaultdict[uuid.UUID, list[LineaRemitoModel]] = defaultdict(list)
    for lr in await _lista(
        session,
        LineaRemitoModel,
        LineaRemitoModel.remito_id.in_([r.id for r in remitos if not r.anulado]),
    ):
        de_remito[lr.remito_id].append(lr)
    de_factura: defaultdict[uuid.UUID, list[LineaFacturaModel]] = defaultdict(list)
    for lf in await _lista(
        session,
        LineaFacturaModel,
        LineaFacturaModel.factura_id.in_([f.id for f in facturas if not f.anulada]),
    ):
        de_factura[lf.factura_id].append(lf)
    comps: list[CompromisoModel] = await _lista(
        session,
        CompromisoModel,
        CompromisoModel.preventiva_id == prev.id,
        CompromisoModel.creado_en,
    )
    de_compromiso: defaultdict[uuid.UUID, list[LineaCompromisoModel]] = defaultdict(list)
    compromiso_de: dict[uuid.UUID, CompromisoModel] = {}
    por_id = {c.id: c for c in comps}
    for lc in await _lista(
        session,
        LineaCompromisoModel,
        LineaCompromisoModel.compromiso_id.in_(list(por_id)),
        LineaCompromisoModel.proveedor_nombre,
    ):
        de_compromiso[lc.compromiso_id].append(lc)
        compromiso_de[lc.factura_id] = por_id[lc.compromiso_id]

    por_proveedor: dict[uuid.UUID, FilaOrden] = {}
    for o in ordenes:
        if o.anulada:
            continue
        mias = [
            Entrega(r, de_remito[r.id])
            for r in remitos
            if r.orden_compra_id == o.id and not r.anulado
        ]
        fact = [
            FilaFactura(f, de_factura[f.id], compromiso_de.get(f.id))
            for f in facturas
            if f.orden_compra_id == o.id and not f.anulada
        ]
        filas = []
        for x in lineas:
            if x.orden_id != o.id:
                continue
            recibidas = [lr for e in mias for lr in e.lineas if lr.linea_id == x.id]
            facturadas = [lf for f in fact for lf in f.lineas if lf.linea_id == x.id]
            filas.append(
                FilaRenglon(
                    x,
                    Renglon(
                        x.orden,
                        x.descripcion,
                        x.unidad,
                        x.cantidad,
                        x.precio_unitario,
                        x.importe,
                        recibida=sum((lr.cantidad for lr in recibidas), CERO),
                        facturada=sum((lf.cantidad for lf in facturadas), CERO),
                        importe_facturado=sum((lf.importe for lf in facturadas), CERO),
                    ),
                    sum((lr.rechazada for lr in recibidas), CERO),
                )
            )
        del_mes = {e.remito.vencimiento_id: e.remito for e in mias if e.remito.vencimiento_id}
        por_proveedor[o.proveedor_id] = FilaOrden(
            o,
            estado_orden(o.cerrada, [f.renglon for f in filas]),
            filas,
            [(v, del_mes.get(v.id)) for v in vencimientos if v.orden_id == o.id],
            mias,
            fact,
        )
    ganado = await compras.ganado_por_proveedor(session, prev.pedido_id)
    return _Cargado(
        [
            FilaProveedor(
                t,
                por_proveedor.get(t.proveedor_id),
                Sugerido(
                    ganado[t.proveedor_id].presupuesto.plazo_entrega,
                    adj.pedido.lugar_entrega,
                    ganado[t.proveedor_id].presupuesto.forma_pago,
                ),
            )
            for t in adj.por_proveedor
        ],
        ordenes,
        remitos,
        facturas,
        [(c, de_compromiso[c.id]) for c in comps],
    )


async def estados(
    session: AsyncSession, proveedores: Mapping[uuid.UUID, Sequence[uuid.UUID]]
) -> dict[uuid.UUID, list[EstadoProveedor]]:
    """Cómo viene cada proveedor adjudicado de varias preventivas, para los listados."""
    if not proveedores:
        return {}
    ids = list(proveedores)
    ordenes = (
        await session.execute(
            select(
                OrdenCompraModel.id,
                OrdenCompraModel.preventiva_id,
                OrdenCompraModel.proveedor_id,
                OrdenCompraModel.cerrada,
            ).where(OrdenCompraModel.preventiva_id.in_(ids), OrdenCompraModel.anulada.is_(False))
        )
    ).all()
    recibido = (
        select(func.coalesce(func.sum(LineaRemitoModel.cantidad), 0))
        .join(RemitoModel, RemitoModel.id == LineaRemitoModel.remito_id)
        .where(
            LineaRemitoModel.linea_id == LineaOrdenCompraModel.id, RemitoModel.anulado.is_(False)
        )
        .correlate(LineaOrdenCompraModel)
        .scalar_subquery()
    )

    async def conjunto(consulta: Any) -> set[uuid.UUID]:
        return set((await session.execute(consulta)).scalars())

    en = [o.id for o in ordenes]
    pendientes = await conjunto(
        select(LineaOrdenCompraModel.orden_id).where(
            LineaOrdenCompraModel.orden_id.in_(en), LineaOrdenCompraModel.cantidad > recibido
        )
    )
    sin_facturar = await conjunto(
        select(RemitoModel.orden_compra_id).where(
            RemitoModel.orden_compra_id.in_(en),
            RemitoModel.anulado.is_(False),
            RemitoModel.factura_id.is_(None),
        )
    )
    sin_comprometer = await conjunto(
        select(FacturaModel.orden_compra_id).where(
            FacturaModel.orden_compra_id.in_(en),
            FacturaModel.anulada.is_(False),
            FacturaModel.id.not_in(select(LineaCompromisoModel.factura_id)),
        )
    )
    de = {
        (o.preventiva_id, o.proveedor_id): EstadoProveedor(
            True,
            falta_recibir=not o.cerrada and o.id in pendientes,
            sin_facturar=o.id in sin_facturar,
            sin_comprometer=o.id in sin_comprometer,
        )
        for o in ordenes
    }
    return {
        prev: [de.get((prev, p), EstadoProveedor(False)) for p in provs]
        for prev, provs in proveedores.items()
    }


async def ejecucion(session: AsyncSession, alcance: Alcance, e: EstadoGasto) -> Ejecucion:
    """Lo que pasó después del decreto. `e` ya controló que el usuario pueda ver el pedido."""
    prev = e.preventiva
    if prev is None or e.decreto is None:
        return Ejecucion()
    x = await _cargar(session, prev, e.adjudicacion)
    oficina, actua = await expedientes.donde_esta(session, alcance, e.expediente.id)
    cfg = await configuracion(session)
    oficina_compras = (await compras.configuracion(session)).oficina_compras
    abierto = actua and e.pedido.estado == EstadoPedido.ADJUDICADO

    def en(oficina_paso: str) -> bool:
        return abierto and oficina == oficina_paso

    vigentes = x.vigentes
    acciones = AccionesEjecucion(
        orden_compra=en(oficina_compras) and any(f.orden is None for f in x.filas),
        anular_orden_compra=en(oficina_compras) and any(not o.entregas for o in vigentes),
        cerrar_orden_compra=en(oficina_compras)
        and any(o.espera_entrega or o.estado == EstadoOrden.CERRADA for o in vigentes),
        remito=en(cfg.oficina_suministro) and any(o.espera_entrega for o in vigentes),
        anular_remito=en(cfg.oficina_suministro) and any(o.sin_facturar for o in vigentes),
        factura=en(oficina_compras) and any(o.sin_facturar for o in vigentes),
        anular_factura=en(oficina_compras) and bool(x.sin_comprometer),
        compromiso=en(cfg.oficina_contaduria) and bool(x.sin_comprometer),
    )
    return Ejecucion(
        x.etapa,
        x.filas,
        [o for o in x.ordenes if o.anulada],
        [r for r in x.remitos if r.anulado],
        [f for f in x.facturas if f.anulada],
        x.compromisos,
        sum((f.importe for f in x.sin_comprometer), Decimal("0.00")),
        acciones,
    )


# --- Pasos -------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Paso9:
    ctx: _Contexto
    preventiva: PreventivaModel
    decreto: DecretoModel
    cargado: _Cargado


async def _tomar9(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, oficina: str, quien: str
) -> _Paso9:
    """Como `_tomar` (que bloquea el pedido: los pasos van de a uno), y además exige el decreto."""
    ctx = await _tomar(session, alcance, id_pedido, oficina, quien)
    if ctx.paso != Paso.AUTORIZADO or ctx.preventiva is None:
        raise GastoInvalido(f"Todavía no corresponde este paso: {ETIQUETA_PASO[ctx.paso].lower()}.")
    prev = ctx.preventiva
    _, _, dec = await _historial(session, prev)
    assert dec is not None
    return _Paso9(ctx, prev, dec, await _cargar(session, prev, ctx.adjudicacion))


async def _de_compras(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> _Paso9:
    oficina = (await compras.configuracion(session)).oficina_compras
    return await _tomar9(session, alcance, id_pedido, oficina, "Compras")


async def _de_suministro(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> _Paso9:
    oficina = (await configuracion(session)).oficina_suministro
    return await _tomar9(session, alcance, id_pedido, oficina, "Suministro")


def _orden(p: _Paso9, id_orden: uuid.UUID) -> FilaOrden:
    for o in p.cargado.vigentes:
        if o.modelo.id == id_orden:
            return o
    raise NoExiste("La orden de compra no existe o está anulada.")


def _ref_oc(o: OrdenCompraModel) -> str:
    return f"orden de compra n.º {o.numero}/{o.anio}"


def _fecha_valida(fecha: date, que: str, desde: date) -> None:
    if fecha > _hoy():
        raise GastoInvalido(f"La fecha {que} no puede ser posterior a hoy.")
    if fecha < desde:
        raise GastoInvalido(
            f"La fecha {que} no puede ser anterior a la preventiva ({formatear_fecha(desde)})."
        )


# --- Orden de compra ---------------------------------------------------------------------------


async def emitir_orden_compra(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_proveedor: uuid.UUID,
    modalidad: str,
    meses: int | None,
    primer_vencimiento: date | None,
    plazo_entrega: str,
    entregar_antes: date | None = None,
    lugar_entrega: str,
    forma_pago: str,
    observaciones: str,
    fojas: int,
) -> OrdenCompraModel:
    p = await _de_compras(session, alcance, id_pedido)
    fila = next(
        (f for f in p.cargado.filas if f.adjudicado.proveedor_id == id_proveedor),
        None,
    )
    if fila is None:
        raise GastoInvalido("Elegí uno de los proveedores que autoriza el decreto.")
    if fila.orden is not None:
        raise GastoInvalido(
            f"{fila.adjudicado.nombre} ya tiene la {_ref_oc(fila.orden.modelo)}: si hay un error, "
            "anulala primero."
        )
    try:
        modo = Modalidad(modalidad)
    except ValueError as exc:
        raise GastoInvalido("Elegí si se entrega o es un servicio mensual.") from exc
    ganado = (await compras.ganado_por_proveedor(session, id_pedido))[id_proveedor]
    fechas: list[date] = []
    if modo == Modalidad.MENSUAL:
        if meses is None or primer_vencimiento is None:
            raise GastoInvalido("Escribí cuántos meses son y cuándo vence el primero.")
        fechas = cronograma(primer_vencimiento, meses)
        for item, _ in ganado.renglones:
            por_mes(item.cantidad, meses, item.descripcion)
    plazo = validar_condicion(plazo_entrega, "El plazo de entrega")
    lugar = validar_condicion(lugar_entrega, "El lugar de entrega")
    pago = validar_condicion(forma_pago, "La forma de pago")
    obs = validar_observaciones(observaciones)
    hoy = _hoy()
    if entregar_antes is not None:
        if modo == Modalidad.MENSUAL:
            raise GastoInvalido("Un servicio mensual ya tiene su vencimiento de cada mes.")
        if entregar_antes < hoy:
            raise GastoInvalido("La fecha límite de entrega no puede ser anterior a hoy.")
    numero = await _siguiente_numero(session, "orden_compra", hoy.year)
    orden = OrdenCompraModel(
        id=uuid.uuid4(),
        anio=hoy.year,
        numero=numero,
        fecha=hoy,
        preventiva_id=p.preventiva.id,
        proveedor_id=id_proveedor,
        proveedor_nombre=fila.adjudicado.nombre[:200],
        proveedor_cuit=ganado.presupuesto.proveedor_cuit,
        importe=fila.adjudicado.total,
        modalidad=modo.value,
        plazo_entrega=plazo,
        entregar_antes=entregar_antes,
        lugar_entrega=lugar,
        forma_pago=pago,
        observaciones=obs,
        anulada=False,
        motivo_anulacion="",
        cerrada=False,
        motivo_cierre="",
        creada_por=_firma(alcance.actor),
        creada_en=ahora_utc(),
    )
    session.add(orden)
    await session.flush()
    detalle = []
    for item, precio in ganado.renglones:
        valor = importe_linea(item.cantidad, precio)
        session.add(
            LineaOrdenCompraModel(
                id=uuid.uuid4(),
                orden_id=orden.id,
                item_id=item.id,
                orden=item.orden,
                descripcion=item.descripcion,
                unidad=item.unidad,
                cantidad=item.cantidad,
                precio_unitario=precio,
                importe=valor,
            )
        )
        detalle.append(
            f"{cantidad_texto(item.cantidad)} {item.unidad} de {item.descripcion}: "
            f"{formatear_pesos(valor)}"
        )
    for n, vence in enumerate(fechas, 1):
        session.add(
            VencimientoOrdenModel(id=uuid.uuid4(), orden_id=orden.id, numero=n, fecha=vence)
        )
    condiciones = [
        *([f"Plazo de entrega: {plazo}."] if plazo else []),
        *([f"Entregar antes del {formatear_fecha(entregar_antes)}."] if entregar_antes else []),
        *([f"Lugar de entrega: {lugar}."] if lugar else []),
        *([f"Forma de pago: {pago}."] if pago else []),
        *(
            [
                f"Servicio mensual: {len(fechas)} meses, el primero vence el "
                f"{formatear_fecha(fechas[0])}."
            ]
            if fechas
            else []
        ),
        *([f"Observaciones: {obs}"] if obs else []),
    ]
    cuerpo = (
        f"Orden de compra n.º {numero}/{hoy.year} del {formatear_fecha(hoy)} a favor de "
        f"{fila.adjudicado.nombre} por {formatear_pesos(orden.importe)}, autorizada por el decreto "
        f"n.º {p.decreto.numero}/{p.decreto.anio}.\n" + "\n".join([*condiciones, *detalle])
    )
    _anotar(session, alcance, p.ctx.expediente, cuerpo, fojas)
    _evento(
        session,
        alcance.actor,
        "gasto.orden_compra",
        "orden_compra",
        str(orden.id),
        {
            "numero": f"{numero}/{hoy.year}",
            "proveedor": str(id_proveedor),
            "importe": str(orden.importe),
            "modalidad": modo.value,
            "pedido": str(id_pedido),
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(f"{fila.adjudicado.nombre} ya tiene su orden de compra.") from exc
    return orden


async def anular_orden_compra(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_orden: uuid.UUID,
    motivo: str,
) -> None:
    p = await _de_compras(session, alcance, id_pedido)
    o = _orden(p, id_orden)
    if o.entregas:
        raise GastoInvalido(
            f"La {_ref_oc(o.modelo)} ya tiene entregas: no se anula. Si el proveedor no va a "
            "entregar el resto, cerrala con lo entregado."
        )
    texto = validar_motivo(motivo)
    o.modelo.anulada = True
    o.modelo.motivo_anulacion = texto
    o.modelo.anulada_por = _firma(alcance.actor)
    o.modelo.anulada_en = ahora_utc()
    await _constancia(
        session,
        alcance,
        p,
        f"Se anula la {_ref_oc(o.modelo)} de {o.modelo.proveedor_nombre}. Motivo: {texto}",
        "gasto.orden_compra.anulada",
        ("orden_compra", o.modelo.id),
        texto,
    )


async def cerrar_orden_compra(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_orden: uuid.UUID,
    cerrar: bool,
    motivo: str,
) -> None:
    """Deja de esperar lo que falta entregar, o vuelve a esperarlo (`cerrar` False)."""
    p = await _de_compras(session, alcance, id_pedido)
    o = _orden(p, id_orden)
    if cerrar and not o.espera_entrega:
        raise GastoInvalido(f"La {_ref_oc(o.modelo)} no tiene nada pendiente de entrega.")
    if not cerrar and o.estado != EstadoOrden.CERRADA:
        raise GastoInvalido(f"La {_ref_oc(o.modelo)} no está cerrada.")
    texto = validar_motivo(motivo)
    o.modelo.cerrada = cerrar
    o.modelo.motivo_cierre = texto if cerrar else ""
    o.modelo.cerrada_por = _firma(alcance.actor) if cerrar else None
    o.modelo.cerrada_en = ahora_utc() if cerrar else None
    falta = "; ".join(
        f"{cantidad_texto(r.pendiente)} {r.unidad} de {r.descripcion}"
        for r in o.por_linea.values()
        if r.pendiente > 0
    )
    que = "Se cierra con lo entregado" if cerrar else "Se vuelve a abrir"
    await _constancia(
        session,
        alcance,
        p,
        f"{que} la {_ref_oc(o.modelo)} de {o.modelo.proveedor_nombre}. "
        f"{'No se recibe' if cerrar else 'Falta recibir'}: {falta}. Motivo: {texto}",
        "gasto.orden_compra.cerrada" if cerrar else "gasto.orden_compra.reabierta",
        ("orden_compra", o.modelo.id),
        texto,
    )


async def _constancia(
    session: AsyncSession,
    alcance: Alcance,
    p: _Paso9,
    texto: str,
    accion: str,
    entidad: tuple[str, uuid.UUID],
    motivo: str,
) -> None:
    """Anota sin fojas, registra el evento y confirma."""
    _anotar(session, alcance, p.ctx.expediente, texto, 0, minimo=0)
    _evento(session, alcance.actor, accion, entidad[0], str(entidad[1]), {"motivo": motivo})
    await session.commit()


# --- Entregas ----------------------------------------------------------------------------------


async def registrar_remito(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_orden: uuid.UUID,
    numero: str,
    fecha: date,
    lineas: Mapping[uuid.UUID, tuple[str, str, str]],
    id_vencimiento: uuid.UUID | None,
    observaciones: str,
    fojas: int,
) -> RemitoModel:
    """`lineas`: por renglón, lo recibido conforme, lo rechazado y por qué. En un servicio mensual
    se conforma un mes entero: van el vencimiento y, si hay, el número de remito."""
    p = await _de_suministro(session, alcance, id_pedido)
    o = _orden(p, id_orden)
    nombre = o.modelo.proveedor_nombre
    if o.estado == EstadoOrden.CERRADA:
        raise GastoInvalido(
            f"Compras cerró la {_ref_oc(o.modelo)} con lo entregado: para recibir algo más, "
            "primero la tiene que volver a abrir."
        )
    if not o.espera_entrega:
        raise GastoInvalido(f"La {_ref_oc(o.modelo)} ya se entregó completa.")
    renglones = o.por_linea
    mes = ""
    if o.modelo.modalidad == Modalidad.MENSUAL:
        total = len(o.vencimientos)
        elegido = next((x for x in o.vencimientos if x[0].id == id_vencimiento), None)
        if elegido is None:
            raise GastoInvalido("Elegí qué mes del servicio se conforma.")
        vence, previo = elegido
        if previo is not None:
            raise GastoInvalido(f"El mes {vence.numero} de {total} ya está conformado.")
        mes = f"mes {vence.numero} de {total}, vencimiento {formatear_fecha(vence.fecha)}"
        nro = validar_numero_remito(numero or f"Mes {vence.numero} de {total}")
        recibido = {
            clave: Recibido(por_mes(r.cantidad, total, r.descripcion))
            for clave, r in renglones.items()
        }
    else:
        nro = validar_numero_remito(numero)
        recibido = {
            clave: Recibido(
                leer_cantidad(si, _nombre(renglones, clave)),
                leer_cantidad(no, _nombre(renglones, clave)),
                por_que,
            )
            for clave, (si, no, por_que) in lineas.items()
        }
    recibido = validar_entrega(renglones, recibido)
    obs = validar_observaciones(observaciones)
    _fecha_valida(fecha, "del remito", p.preventiva.fecha)
    rem = RemitoModel(
        id=uuid.uuid4(),
        preventiva_id=p.preventiva.id,
        proveedor_id=o.modelo.proveedor_id,
        proveedor_nombre=nombre,
        orden_compra_id=o.modelo.id,
        vencimiento_id=id_vencimiento if mes else None,
        numero=nro,
        fecha=fecha,
        observaciones=obs,
        anulado=False,
        motivo_anulacion="",
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(rem)
    await _guardar(session, f"El remito n.º {nro} de {nombre} ya está cargado.")
    detalle, faltan = [], []
    for clave, r in renglones.items():
        x = recibido.get(clave)
        queda = r.pendiente - (x.cantidad if x else CERO)
        if queda > 0:
            faltan.append(f"{cantidad_texto(queda)} {r.unidad} de {r.descripcion}")
        if x is None:
            continue
        session.add(
            LineaRemitoModel(
                remito_id=rem.id,
                linea_id=clave,
                cantidad=x.cantidad,
                rechazada=x.rechazada,
                motivo_rechazo=x.motivo,
            )
        )
        detalle.append(
            f"{r.descripcion}: {cantidad_texto(x.cantidad)} {r.unidad}"
            + (
                f"; se rechazan {cantidad_texto(x.rechazada)} ({x.motivo})"
                if x.rechazada > 0
                else ""
            )
        )
    cuerpo = (
        (f"Servicio conformado ({mes})" if mes else "Recepción de bienes")
        + f": remito n.º {nro} de {nombre} del {formatear_fecha(fecha)}, recibido conforme. "
        f"{_ref_oc(o.modelo).capitalize()}.\n"
        + "\n".join(detalle)
        + (f"\nFalta recibir: {'; '.join(faltan)}." if faltan else "\nLa orden queda completa.")
        + (f"\nObservaciones: {obs}" if obs else "")
    )
    _anotar(session, alcance, p.ctx.expediente, cuerpo, fojas)
    _evento(
        session,
        alcance.actor,
        "gasto.remito",
        "remito",
        str(rem.id),
        {
            "numero": nro,
            "proveedor": str(o.modelo.proveedor_id),
            "orden_compra": str(o.modelo.id),
            "pedido": str(id_pedido),
        },
    )
    await session.commit()
    return rem


async def _guardar(session: AsyncSession, repetido: str) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(repetido) from exc


def _nombre(renglones: Mapping[uuid.UUID, Renglon], clave: uuid.UUID) -> str:
    r = renglones.get(clave)
    return f"«{r.descripcion}»" if r else "un renglón"


async def anular_remito(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_remito: uuid.UUID,
    motivo: str,
) -> RemitoModel:
    p = await _de_suministro(session, alcance, id_pedido)
    rem = await session.get(RemitoModel, id_remito, with_for_update=True)
    if rem is None or rem.preventiva_id != p.preventiva.id or rem.anulado:
        raise NoExiste("El remito no existe o ya está anulado.")
    if rem.factura_id is not None:
        raise GastoInvalido(
            f"El remito n.º {rem.numero} de {rem.proveedor_nombre} ya está facturado: Compras "
            "tiene que anular la factura primero."
        )
    texto = validar_motivo(motivo)
    rem.anulado = True
    rem.motivo_anulacion = texto
    rem.anulado_por = _firma(alcance.actor)
    rem.anulado_en = ahora_utc()
    await _constancia(
        session,
        alcance,
        p,
        f"Se anula el remito n.º {rem.numero} de {rem.proveedor_nombre}. Motivo: {texto}",
        "gasto.remito.anulado",
        ("remito", rem.id),
        texto,
    )
    return rem


# --- Facturas ----------------------------------------------------------------------------------


async def registrar_factura(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_orden: uuid.UUID,
    remitos: Sequence[uuid.UUID],
    lineas: Mapping[uuid.UUID, tuple[str, str]],
    tipo: str,
    punto_venta: int,
    numero: int,
    fecha: date,
    importe: str,
    cae: str,
    fojas: int,
) -> FacturaModel:
    """`remitos`: las entregas que cubre. `lineas`: por renglón, la cantidad y el precio unitario
    que dice la factura; se comparan con lo recibido y con la orden."""
    p = await _de_compras(session, alcance, id_pedido)
    o = _orden(p, id_orden)
    nombre = o.modelo.proveedor_nombre
    if not o.sin_facturar:
        raise GastoInvalido(
            f"{nombre} no tiene entregas sin facturar: el remito conformado lo agrega Suministro."
        )
    elegidas = [e for e in o.sin_facturar if e.remito.id in set(remitos)]
    if not elegidas or len(elegidas) != len(set(remitos)):
        raise GastoInvalido("Elegí las entregas que cubre la factura, entre las no facturadas.")
    t = validar_tipo_factura(tipo)
    pv = validar_punto_venta(punto_venta)
    nro = validar_numero_factura(numero)
    monto = leer_importe(importe, "el importe de la factura")
    renglones = o.por_linea
    recibido: defaultdict[uuid.UUID, Decimal] = defaultdict(lambda: CERO)
    for entrega in elegidas:
        for lr in entrega.lineas:
            if lr.cantidad > 0:
                recibido[lr.linea_id] += lr.cantidad
    facturado = {
        clave: Facturado(
            leer_cantidad(cantidad, _nombre(renglones, clave)),
            leer_precio(precio, _nombre(renglones, clave)),
        )
        for clave, (cantidad, precio) in lineas.items()
    }
    importes = controlar_factura(renglones, recibido, facturado, monto)
    codigo = validar_cae(cae)
    _fecha_valida(fecha, "de la factura", p.preventiva.fecha)
    fac = FacturaModel(
        id=uuid.uuid4(),
        preventiva_id=p.preventiva.id,
        proveedor_id=o.modelo.proveedor_id,
        proveedor_nombre=nombre,
        orden_compra_id=o.modelo.id,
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
    await _guardar(
        session,
        f"La {comprobante(t, pv, nro)} de {nombre} ya está cargada en este u otro expediente.",
    )
    for clave, valor in importes.items():
        session.add(
            LineaFacturaModel(
                factura_id=fac.id,
                linea_id=clave,
                cantidad=recibido[clave],
                precio_unitario=renglones[clave].precio,
                importe=valor,
            )
        )
    for entrega in elegidas:
        entrega.remito.factura_id = fac.id
    cuales = ", ".join(e.remito.numero for e in elegidas)
    cuerpo = (
        f"{comprobante(t, pv, nro)} de {nombre} del {formatear_fecha(fecha)} "
        f"por {formatear_pesos(monto)}"
        + (f" (CAE {codigo})" if codigo else "")
        + f". Coincide con la {_ref_oc(o.modelo)} y con lo recibido en "
        + (f"el remito n.º {cuales}." if len(elegidas) == 1 else f"los remitos n.º {cuales}.")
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
            "proveedor": str(o.modelo.proveedor_id),
            "orden_compra": str(o.modelo.id),
            "remitos": [str(e.remito.id) for e in elegidas],
            "importe": str(monto),
            "pedido": str(id_pedido),
        },
    )
    await session.commit()
    return fac


async def anular_factura(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_factura: uuid.UUID,
    motivo: str,
) -> FacturaModel:
    p = await _de_compras(session, alcance, id_pedido)
    fac = await session.get(FacturaModel, id_factura, with_for_update=True)
    if fac is None or fac.preventiva_id != p.preventiva.id or fac.anulada:
        raise NoExiste("La factura no existe o ya está anulada.")
    for comp, lineas in p.cargado.compromisos:
        if any(lc.factura_id == fac.id for lc in lineas):
            raise GastoInvalido(
                f"Contaduría ya emitió el compromiso n.º {comp.numero}/{comp.anio} con esta "
                "factura: no se puede cambiar."
            )
    texto = validar_motivo(motivo)
    fac.anulada = True
    fac.motivo_anulacion = texto
    fac.anulada_por = _firma(alcance.actor)
    fac.anulada_en = ahora_utc()
    for rem in p.cargado.remitos:
        if rem.factura_id == fac.id:
            rem.factura_id = None  # la entrega vuelve a estar sin facturar
    await _constancia(
        session,
        alcance,
        p,
        f"Se anula la {comprobante(fac.tipo, fac.punto_venta, fac.numero)} de "
        f"{fac.proveedor_nombre}. Motivo: {texto}",
        "gasto.factura.anulada",
        ("factura", fac.id),
        texto,
    )
    return fac


# --- Compromiso --------------------------------------------------------------------------------


async def emitir_compromiso(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, *, fojas: int
) -> CompromisoModel:
    cfg = await configuracion(session)
    p = await _tomar9(session, alcance, id_pedido, cfg.oficina_contaduria, "Contaduría")
    facturas = p.cargado.sin_comprometer
    if not facturas:
        raise GastoInvalido(
            "Todavía no corresponde el compromiso: no hay facturas sin comprometer "
            f"({ETIQUETA_ETAPA[p.cargado.etapa].lower()})."
        )
    total = sum((f.importe for f in facturas), Decimal("0.00"))
    antes = sum((c.importe for c, _ in p.cargado.compromisos), Decimal("0.00"))
    resto = p.preventiva.importe - antes - total
    if resto < 0:
        raise GastoInvalido(
            f"Con {formatear_pesos(total)} lo comprometido pasaría los "
            f"{formatear_pesos(p.preventiva.importe)} que autoriza el decreto."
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
        + (f" Quedan sin comprometer {formatear_pesos(resto)} de la preventiva." if resto else "")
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
        raise Repetido("Alguna de las facturas ya tiene compromiso de gastos.") from exc
    return comp


async def etapa_de(session: AsyncSession, prev: PreventivaModel) -> Etapa:
    """Para el listado: la etapa de una preventiva con decreto."""
    adj = await compras.adjudicacion(session, prev.pedido_id)
    return (await _cargar(session, prev, adj)).etapa


async def orden_compra_pdf(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_orden: uuid.UUID
) -> tuple[str, bytes]:
    e = await estado(session, alcance, id_pedido)  # controla que lo pueda ver
    o = await session.get(OrdenCompraModel, id_orden)
    if o is None or e.preventiva is None or o.preventiva_id != e.preventiva.id or not e.decreto:
        raise NoExiste("La orden de compra no existe.")
    lineas: list[LineaOrdenCompraModel] = await _lista(
        session,
        LineaOrdenCompraModel,
        LineaOrdenCompraModel.orden_id == o.id,
        LineaOrdenCompraModel.orden,
    )
    vencimientos: list[VencimientoOrdenModel] = await _lista(
        session,
        VencimientoOrdenModel,
        VencimientoOrdenModel.orden_id == o.id,
        VencimientoOrdenModel.numero,
    )
    oficina = await session.get(
        OficinaModel, (await compras.configuracion(session)).oficina_compras
    )
    valores = {p.definicion.clave: p.valor for p in await parametros.listar(session, True)}
    municipio = valores.get("municipio_nombre") or ""
    contenido = orden_compra_en_pdf(
        OrdenCompraPdf(
            organismo=f"Municipalidad de {municipio}" if municipio else "Municipalidad",
            oficina=oficina.nombre if oficina else "Compras",
            numero=f"{o.numero}/{o.anio}",
            fecha=o.fecha,
            expediente=identificacion(e.expediente.numero, e.expediente.letra, e.expediente.anio),
            decreto=f"{e.decreto.numero}/{e.decreto.anio}",
            proveedor=o.proveedor_nombre,
            cuit=formatear_cuit(o.proveedor_cuit),
            plazo_entrega=o.plazo_entrega,
            entregar_antes=o.entregar_antes,
            lugar_entrega=o.lugar_entrega,
            forma_pago=o.forma_pago,
            observaciones=o.observaciones,
            anulada=o.anulada,
            total=o.importe,
            renglones=tuple(
                RenglonOrden(
                    x.orden,
                    x.descripcion,
                    cantidad_texto(x.cantidad),
                    x.unidad,
                    x.precio_unitario,
                    x.importe,
                )
                for x in lineas
            ),
            vencimientos=tuple(v.fecha for v in vencimientos),
        )
    )
    return f"orden-de-compra-{o.numero}-{o.anio}.pdf", contenido


__all__ = [
    "AccionesEjecucion",
    "Ejecucion",
    "FilaProveedor",
    "SinPermisoGasto",
    "anular_factura",
    "anular_orden_compra",
    "anular_remito",
    "cerrar_orden_compra",
    "ejecucion",
    "emitir_compromiso",
    "emitir_orden_compra",
    "estados",
    "etapa_de",
    "orden_compra_pdf",
    "registrar_factura",
    "registrar_remito",
]
