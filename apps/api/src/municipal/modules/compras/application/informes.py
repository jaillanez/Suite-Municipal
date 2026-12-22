"""Informes de compras: último precio pagado, gasto, demoras y ficha del proveedor.

Solo lee. Todo sale de lo que ya registran Compras, Gasto y Tesorería, y cada persona ve las
compras de los expedientes que puede consultar: dos oficinas pueden ver totales distintos.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.asistente.application.circuito import oficinas as oficinas_del_circuito
from municipal.modules.compras.application import servicio, tablero
from municipal.modules.compras.application.servicio import NoExiste, SinPermisoCompras
from municipal.modules.compras.domain.contratacion import clave_articulo
from municipal.modules.compras.domain.informes import (
    ETIQUETA_PASO,
    Cumplimiento,
    Demora,
    Hito,
    cumplimiento,
    dias_por_paso,
    en_espera,
    resumir,
    subio_mucho,
    variacion,
)
from municipal.modules.compras.domain.reglas import CompraInvalida, EstadoPedido, importe_linea
from municipal.modules.compras.infrastructure.models import (
    ItemModel,
    PedidoModel,
    PrecioModel,
    PresupuestoModel,
)
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import EstadoExpediente, identificacion
from municipal.modules.expedientes.infrastructure.models import ExpedienteModel, OficinaModel
from municipal.modules.gasto.domain.orden_compra import Modalidad
from municipal.modules.gasto.domain.reglas import ResultadoIntervencion
from municipal.modules.gasto.infrastructure.models import (
    FacturaModel,
    LineaFacturaModel,
    LineaOrdenCompraModel,
    LineaRemitoModel,
    OrdenCompraModel,
    PreventivaModel,
    RemitoModel,
)
from municipal.modules.proveedores.infrastructure.models import ProveedorModel, RubroModel
from municipal.modules.tesoreria.infrastructure.models import (
    LineaOrdenModel,
    OrdenPagoModel,
    PagoModel,
)
from municipal.shared.domain.excel import NEGRITA, NORMAL, Celda, Hoja, armar_xlsx
from municipal.shared.domain.tiempo import fecha_local, formatear_fecha, hoy_local

CERO = Decimal("0.00")


def _exigir_participa(alcance: Alcance) -> None:
    if not alcance.participa:
        raise SinPermisoCompras(expedientes.SIN_ACCESO)


def _solo_visibles(alcance: Alcance) -> list[ColumnElement[bool]]:
    visibles = expedientes.condicion_visibles(alcance)
    return [] if visibles is None else [visibles]


# --- Último precio pagado ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UltimoPrecio:
    item_id: uuid.UUID
    precio: Decimal
    fecha: date  # del pago
    proveedor: str
    pedido_id: uuid.UUID
    pedido: str
    cambios: list[tuple[uuid.UUID, Decimal, bool]]  # presupuesto, variación en % y si es alta


async def ultimos_precios(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID
) -> tuple[int | None, list[UltimoPrecio]]:
    """Por renglón, lo último que se pagó por el mismo artículo y unidad en otra compra, y cuánto
    cambió cada presupuesto. Se compara la descripción sin tildes, mayúsculas ni signos."""
    d = await servicio.detalle(session, alcance, id_pedido)  # controla permiso y precios cerrados
    limite = (await servicio.configuracion(session)).aviso_suba_pct
    if not d.items:
        return limite, []
    consulta = (
        select(
            LineaOrdenCompraModel.descripcion,
            LineaOrdenCompraModel.unidad,
            LineaFacturaModel.precio_unitario,
            PagoModel.fecha,
            PagoModel.creado_en,
            FacturaModel.proveedor_nombre,
            PedidoModel.id,
            PedidoModel.numero,
            PedidoModel.anio,
        )
        .join(LineaFacturaModel, LineaFacturaModel.linea_id == LineaOrdenCompraModel.id)
        .join(FacturaModel, FacturaModel.id == LineaFacturaModel.factura_id)
        .join(LineaOrdenModel, LineaOrdenModel.factura_id == FacturaModel.id)
        .join(PagoModel, PagoModel.linea_id == LineaOrdenModel.id)
        .join(PreventivaModel, PreventivaModel.id == FacturaModel.preventiva_id)
        .join(PedidoModel, PedidoModel.id == PreventivaModel.pedido_id)
        .join(ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id)
        .where(
            PagoModel.anulado.is_(False),
            FacturaModel.anulada.is_(False),
            PedidoModel.id != id_pedido,
            *_solo_visibles(alcance),
        )
        # Uno por descripción: el resto de la comparación (tildes, signos) se hace abajo.
        .distinct(LineaOrdenCompraModel.descripcion, LineaOrdenCompraModel.unidad)
        .order_by(
            LineaOrdenCompraModel.descripcion,
            LineaOrdenCompraModel.unidad,
            PagoModel.fecha.desc(),
            PagoModel.creado_en.desc(),
        )
    )
    ultimos: dict[tuple[str, str], Any] = {}
    for f in (await session.execute(consulta)).all():
        clave = (clave_articulo(f.descripcion), clave_articulo(f.unidad))
        previo = ultimos.get(clave)
        if previo is None or (f.fecha, f.creado_en) > (previo.fecha, previo.creado_en):
            ultimos[clave] = f
    salida = []
    for i in d.items:
        u = ultimos.get((clave_articulo(i.descripcion), clave_articulo(i.unidad)))
        if u is None:
            continue
        cambios = []
        for p in d.presupuestos:
            precio = d.precios.get((p.id, i.id))
            pct = None if precio is None else variacion(u.precio_unitario, precio)
            if precio is not None and pct is not None:
                cambios.append((p.id, pct, subio_mucho(u.precio_unitario, precio, limite)))
        salida.append(
            UltimoPrecio(
                i.id,
                u.precio_unitario,
                u.fecha,
                u.proveedor_nombre,
                u.id,
                f"{u.numero}/{u.anio}",
                cambios,
            )
        )
    return limite, salida


# --- Gasto -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Periodo:
    desde: date
    hasta: date


def periodo(desde: date | None, hasta: date | None) -> Periodo:
    """Sin fechas: del 1.º de enero a hoy."""
    fin = hasta or hoy_local(get_settings().municipio_timezone)
    inicio = desde or date(fin.year, 1, 1)
    if inicio > fin:
        raise CompraInvalida("La fecha «desde» no puede ser posterior a «hasta».")
    return Periodo(inicio, fin)


@dataclass(frozen=True, slots=True)
class FiltrosGasto:
    oficina: str = ""
    rubro_id: uuid.UUID | None = None
    proveedor_id: uuid.UUID | None = None


ORDENADO, FACTURADO, PAGADO = "ordenado", "facturado", "pagado"
ETIQUETA_MEDIDA = {
    ORDENADO: "Orden de compra",
    FACTURADO: "Factura",
    PAGADO: "Pago",
}


@dataclass(frozen=True, slots=True)
class Movimiento:
    medida: str
    fecha: date
    importe: Decimal
    pedido_id: uuid.UUID
    pedido: str
    expediente: str
    oficina: str
    oficina_nombre: str
    rubro_id: uuid.UUID | None
    rubro: str | None
    proveedor_id: uuid.UUID
    proveedor: str


@dataclass(frozen=True, slots=True)
class Renglon:
    clave: str
    nombre: str
    compras: int
    ordenado: Decimal
    facturado: Decimal
    pagado: Decimal


@dataclass(frozen=True, slots=True)
class InformeGasto:
    periodo: Periodo
    total: Renglon
    por_proveedor: list[Renglon]
    por_rubro: list[Renglon]
    por_oficina: list[Renglon]
    por_mes: list[Renglon]
    movimientos: list[Movimiento]


def _entregado() -> ColumnElement[Any]:
    """Lo recibido de una orden, a los precios de la orden."""
    return (
        select(
            func.coalesce(
                func.sum(
                    func.round(LineaRemitoModel.cantidad * LineaOrdenCompraModel.precio_unitario, 2)
                ),
                0,
            )
        )
        .join(LineaOrdenCompraModel, LineaOrdenCompraModel.id == LineaRemitoModel.linea_id)
        .join(RemitoModel, RemitoModel.id == LineaRemitoModel.remito_id)
        .where(
            LineaOrdenCompraModel.orden_id == OrdenCompraModel.id, RemitoModel.anulado.is_(False)
        )
        .correlate(OrdenCompraModel)
        .scalar_subquery()
    )


async def _movimientos(
    session: AsyncSession, alcance: Alcance, p: Periodo, f: FiltrosGasto
) -> list[Movimiento]:
    def con_compra(consulta: Select[Any], fecha: Any) -> Select[Any]:
        c = (
            consulta.join(PedidoModel, PedidoModel.id == PreventivaModel.pedido_id)
            .join(ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id)
            .join(OficinaModel, OficinaModel.codigo == PedidoModel.oficina_solicitante)
            .outerjoin(RubroModel, RubroModel.id == PedidoModel.rubro_id)
            .where(fecha.between(p.desde, p.hasta), *_solo_visibles(alcance))
        )
        if f.oficina:
            c = c.where(PedidoModel.oficina_solicitante == f.oficina)
        if f.rubro_id is not None:
            c = c.where(PedidoModel.rubro_id == f.rubro_id)
        if f.proveedor_id is not None:
            c = c.where(ProveedorModel.id == f.proveedor_id)
        return c

    compra = (
        PedidoModel.id.label("pedido_id"),
        PedidoModel.numero,
        PedidoModel.anio,
        ExpedienteModel.numero.label("exp_numero"),
        ExpedienteModel.letra.label("exp_letra"),
        ExpedienteModel.anio.label("exp_anio"),
        PedidoModel.oficina_solicitante.label("oficina"),
        OficinaModel.nombre.label("oficina_nombre"),
        RubroModel.id.label("rubro_id"),
        RubroModel.nombre.label("rubro"),
        ProveedorModel.id.label("proveedor_id"),
        ProveedorModel.razon_social.label("proveedor"),
    )
    # De una orden cerrada con menos de lo pedido cuenta solo lo que se entregó.
    ordenado = case((OrdenCompraModel.cerrada, _entregado()), else_=OrdenCompraModel.importe)
    consultas = {
        ORDENADO: con_compra(
            select(OrdenCompraModel.fecha.label("fecha"), ordenado.label("importe"), *compra)
            .select_from(OrdenCompraModel)
            .join(ProveedorModel, ProveedorModel.id == OrdenCompraModel.proveedor_id)
            .join(PreventivaModel, PreventivaModel.id == OrdenCompraModel.preventiva_id)
            .where(OrdenCompraModel.anulada.is_(False)),
            OrdenCompraModel.fecha,
        ),
        FACTURADO: con_compra(
            select(
                FacturaModel.fecha.label("fecha"), FacturaModel.importe.label("importe"), *compra
            )
            .select_from(FacturaModel)
            .join(ProveedorModel, ProveedorModel.id == FacturaModel.proveedor_id)
            .join(PreventivaModel, PreventivaModel.id == FacturaModel.preventiva_id)
            .where(FacturaModel.anulada.is_(False)),
            FacturaModel.fecha,
        ),
        PAGADO: con_compra(
            select(PagoModel.fecha.label("fecha"), PagoModel.importe.label("importe"), *compra)
            .select_from(PagoModel)
            .join(ProveedorModel, ProveedorModel.id == PagoModel.proveedor_id)
            .join(OrdenPagoModel, OrdenPagoModel.id == PagoModel.orden_pago_id)
            .join(PreventivaModel, PreventivaModel.id == OrdenPagoModel.preventiva_id)
            .where(PagoModel.anulado.is_(False)),
            PagoModel.fecha,
        ),
    }
    salida = [
        Movimiento(
            medida,
            x.fecha,
            Decimal(x.importe),
            x.pedido_id,
            f"{x.numero}/{x.anio}",
            identificacion(x.exp_numero, x.exp_letra, x.exp_anio),
            x.oficina,
            x.oficina_nombre,
            x.rubro_id,
            x.rubro,
            x.proveedor_id,
            x.proveedor,
        )
        for medida, consulta in consultas.items()
        for x in (await session.execute(consulta)).all()
    ]
    return sorted(salida, key=lambda m: (m.fecha, m.pedido, m.proveedor))


def _renglon(clave: str, nombre: str, movimientos: Iterable[Movimiento]) -> Renglon:
    suma = {ORDENADO: CERO, FACTURADO: CERO, PAGADO: CERO}
    pedidos = set()
    for m in movimientos:
        suma[m.medida] += m.importe
        pedidos.add(m.pedido_id)
    return Renglon(clave, nombre, len(pedidos), suma[ORDENADO], suma[FACTURADO], suma[PAGADO])


def _agrupar(
    movimientos: Iterable[Movimiento], por: Callable[[Movimiento], tuple[str, str]]
) -> list[Renglon]:
    grupos: defaultdict[tuple[str, str], list[Movimiento]] = defaultdict(list)
    for m in movimientos:
        grupos[por(m)].append(m)
    return [_renglon(clave, nombre, ms) for (clave, nombre), ms in grupos.items()]


async def gasto(
    session: AsyncSession, alcance: Alcance, p: Periodo, filtros: FiltrosGasto
) -> InformeGasto:
    _exigir_participa(alcance)
    ms = await _movimientos(session, alcance, p, filtros)

    def mayor(r: Renglon) -> tuple[Decimal, Decimal, Decimal, str]:
        return (-r.pagado, -r.facturado, -r.ordenado, r.nombre)

    return InformeGasto(
        periodo=p,
        total=_renglon("", "Total", ms),
        por_proveedor=sorted(_agrupar(ms, lambda m: (str(m.proveedor_id), m.proveedor)), key=mayor),
        por_rubro=sorted(
            _agrupar(ms, lambda m: (str(m.rubro_id or ""), m.rubro or "Sin rubro")), key=mayor
        ),
        por_oficina=sorted(_agrupar(ms, lambda m: (m.oficina, m.oficina_nombre)), key=mayor),
        por_mes=sorted(
            _agrupar(ms, lambda m: (f"{m.fecha:%Y-%m}", f"{m.fecha:%m/%Y}")),
            key=lambda r: r.clave,
        ),
        movimientos=ms,
    )


def gasto_en_excel(g: InformeGasto) -> tuple[str, bytes]:
    rango = f"Del {formatear_fecha(g.periodo.desde)} al {formatear_fecha(g.periodo.hasta)}"

    def fila(r: Renglon, estilo: int, importes: int) -> list[Celda]:
        return [
            (r.nombre, estilo),
            (r.compras, estilo),
            *((v, importes) for v in (r.ordenado, r.facturado, r.pagado)),
        ]

    def resumen(nombre: str, columna: str, renglones: list[Renglon]) -> Hoja:
        titulos = (columna, "Compras", "Ordenado", "Facturado", "Pagado")
        return Hoja(
            nombre,
            [
                [(f"Compras: gasto {nombre.lower()}", NEGRITA)],
                [(rango, NORMAL)],
                [],
                [(t, NEGRITA) for t in titulos],
                *(fila(r, NORMAL, NORMAL) for r in renglones),
                fila(g.total, NEGRITA, 4),
            ],
            [48, 10, 18, 18, 18],
        )

    columnas = ("Fecha", "Qué es", "Pedido", "Expediente", "Oficina", "Rubro", "Proveedor")
    detalle = Hoja(
        "Detalle",
        [
            [(t, NEGRITA) for t in (*columnas, "Importe")],
            *(
                [
                    (v, NORMAL)
                    for v in (
                        m.fecha,
                        ETIQUETA_MEDIDA[m.medida],
                        m.pedido,
                        m.expediente,
                        m.oficina_nombre,
                        m.rubro or "Sin rubro",
                        m.proveedor,
                        m.importe,
                    )
                ]
                for m in g.movimientos
            ),
        ],
        [12, 18, 12, 18, 34, 28, 40, 18],
    )
    contenido = armar_xlsx(
        [
            resumen("Por proveedor", "Proveedor", g.por_proveedor),
            resumen("Por rubro", "Rubro", g.por_rubro),
            resumen("Por oficina", "Oficina que pide", g.por_oficina),
            resumen("Por mes", "Mes", g.por_mes),
            detalle,
        ]
    )
    nombre = f"gasto-en-compras-{g.periodo.desde:%Y%m%d}-{g.periodo.hasta:%Y%m%d}.xlsx"
    return nombre, contenido


# --- Demoras -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Caso:
    pedido_id: uuid.UUID
    pedido: str
    dias: int


@dataclass(frozen=True, slots=True)
class PasoMedido:
    paso: Hito
    etiqueta: str
    oficina: str
    demora: Demora | None
    peor: Caso | None
    esperando: int  # compras que hoy esperan este paso
    espera_mayor: Caso | None


@dataclass(frozen=True, slots=True)
class InformeDemoras:
    periodo: Periodo
    compras: int
    total: Demora | None  # del pedido confirmado al primer pago
    pasos: list[PasoMedido]


async def demoras(
    session: AsyncSession, alcance: Alcance, p: Periodo, *, oficina: str = ""
) -> InformeDemoras:
    """Cuánto tardó cada paso en las compras pedidas en el período."""
    _exigir_participa(alcance)
    consulta = (
        select(PedidoModel, ExpedienteModel.estado)
        .join(ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id)
        .where(
            PedidoModel.confirmado_en.is_not(None),
            PedidoModel.estado != EstadoPedido.BORRADOR,
            PedidoModel.fecha.between(p.desde, p.hasta),
            *_solo_visibles(alcance),
        )
        .order_by(PedidoModel.anio, PedidoModel.numero)
    )
    if oficina:
        consulta = consulta.where(PedidoModel.oficina_solicitante == oficina)
    pedidos = list((await session.execute(consulta)).tuples())
    registrado = await tablero.registrado_de(session, [x.id for x, _ in pedidos])
    tz = get_settings().municipio_timezone
    hoy = hoy_local(tz)
    preventivas = {m.preventiva.id: m for m in registrado.values() if m.preventiva is not None}

    async def primeros(modelo: Any, momento: Any, anulado: Any) -> dict[uuid.UUID, Any]:
        filas = await session.execute(
            select(modelo.preventiva_id, func.min(momento))
            .where(modelo.preventiva_id.in_(preventivas), anulado.is_(False))
            .group_by(modelo.preventiva_id)
        )
        return {i: cuando for i, cuando in filas.tuples()}

    ordenes = await primeros(OrdenCompraModel, OrdenCompraModel.creada_en, OrdenCompraModel.anulada)
    remitos = await primeros(RemitoModel, RemitoModel.creado_en, RemitoModel.anulado)

    dias: defaultdict[Hito, list[Caso]] = defaultdict(list)
    esperas: defaultdict[Hito, list[Caso]] = defaultdict(list)
    totales: list[int] = []
    for pedido, estado_expediente in pedidos:
        m = registrado[pedido.id]
        prev = m.preventiva
        adjudicado = pedido.estado == EstadoPedido.ADJUDICADO
        inter, dic = m.intervenciones, m.dictamenes
        momentos = {
            Hito.CONFIRMADO: pedido.confirmado_en,
            Hito.ADJUDICADO: pedido.adjudicado_en if adjudicado else None,
            Hito.PREVENTIVA: prev.creada_en if prev else None,
            Hito.FACTIBILIDAD: prev.factibilidad_en if prev else None,
            Hito.INTERVENCION: inter[-1].creada_en
            if inter and inter[-1].resultado != ResultadoIntervencion.OBSERVADA
            else None,
            Hito.DICTAMEN: dic[-1].creado_en if dic and dic[-1].conforme else None,
            Hito.DECRETO: m.decreto.creado_en if m.decreto else None,
            Hito.ORDEN_COMPRA: ordenes.get(prev.id) if prev else None,
            Hito.ENTREGA: remitos.get(prev.id) if prev else None,
            Hito.FACTURA: min((x.creada_en for x in m.facturas), default=None),
            Hito.COMPROMISO: min((x.creado_en for x in m.compromisos), default=None),
            Hito.ORDEN_PAGO: min((x.creada_en for x in m.ordenes), default=None),
            Hito.PAGO: min((x.creado_en for x in m.pagos), default=None),
        }
        hitos = {h: fecha_local(cuando, tz) for h, cuando in momentos.items() if cuando is not None}
        nombre = f"{pedido.numero}/{pedido.anio}"
        for h, n in dias_por_paso(hitos).items():
            dias[h].append(Caso(pedido.id, nombre, n))
        espera = en_espera(hitos, hoy)
        if espera is not None and estado_expediente != EstadoExpediente.ARCHIVADO:
            esperas[espera[0]].append(Caso(pedido.id, nombre, espera[1]))
        if Hito.PAGO in hitos:
            totales.append(max(0, (hitos[Hito.PAGO] - hitos[Hito.CONFIRMADO]).days))

    ofi = await oficinas_del_circuito(session)
    hace = {
        Hito.ADJUDICADO: ofi.compras,
        Hito.PREVENTIVA: ofi.contaduria,
        Hito.FACTIBILIDAD: ofi.hacienda,
        Hito.INTERVENCION: ofi.auditoria,
        Hito.DICTAMEN: ofi.legal,
        Hito.DECRETO: ofi.intendencia,
        Hito.ORDEN_COMPRA: ofi.compras,
        Hito.ENTREGA: ofi.suministro,
        Hito.FACTURA: ofi.compras,
        Hito.COMPROMISO: ofi.contaduria,
        Hito.ORDEN_PAGO: ofi.contaduria,
        Hito.PAGO: ofi.tesoreria,
    }

    def peor(casos: list[Caso]) -> Caso | None:
        return max(casos, key=lambda c: c.dias, default=None)

    return InformeDemoras(
        periodo=p,
        compras=len(pedidos),
        total=resumir(totales),
        pasos=[
            PasoMedido(
                h,
                etiqueta,
                hace[h],
                resumir(c.dias for c in dias[h]),
                peor(dias[h]),
                len(esperas[h]),
                peor(esperas[h]),
            )
            for h, etiqueta in ETIQUETA_PASO.items()
        ],
    )


# --- Ficha del proveedor -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ganada:
    """Lo que ganó en una compra y cómo vino la entrega."""

    pedido_id: uuid.UUID
    pedido: str
    adjudicado_el: date
    oficina: str
    articulos: list[str]
    importe: Decimal
    orden: str | None
    limite: date | None
    completa_el: date | None
    cumplimiento: Cumplimiento | None  # None: todavía sin orden, o servicio mensual
    atraso: int
    mensual: bool


@dataclass(frozen=True, slots=True)
class Rechazo:
    pedido_id: uuid.UUID
    pedido: str
    fecha: date
    remito: str
    articulo: str
    cantidad: Decimal
    unidad: str
    motivo: str


@dataclass(frozen=True, slots=True)
class FichaProveedor:
    proveedor: ProveedorModel
    adjudicado: Decimal
    ganadas: list[Ganada]
    rechazos: list[Rechazo]


async def ficha_proveedor(
    session: AsyncSession, alcance: Alcance, id_proveedor: uuid.UUID
) -> FichaProveedor:
    _exigir_participa(alcance)
    proveedor = await session.get(ProveedorModel, id_proveedor)
    if proveedor is None:
        raise NoExiste("El proveedor no existe.")
    tz = get_settings().municipio_timezone
    renglones = (
        await session.execute(
            select(PedidoModel, ItemModel, PrecioModel.precio_unitario)
            .join(ItemModel, ItemModel.pedido_id == PedidoModel.id)
            .join(PresupuestoModel, PresupuestoModel.id == ItemModel.presupuesto_adjudicado_id)
            .join(
                PrecioModel,
                (PrecioModel.item_id == ItemModel.id)
                & (PrecioModel.presupuesto_id == PresupuestoModel.id),
            )
            .join(ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id)
            .where(
                PresupuestoModel.proveedor_id == id_proveedor,
                PedidoModel.estado == EstadoPedido.ADJUDICADO,
                *_solo_visibles(alcance),
            )
            .order_by(PedidoModel.adjudicado_en.desc(), PedidoModel.id, ItemModel.orden)
        )
    ).tuples()
    pedidos: dict[uuid.UUID, PedidoModel] = {}
    ganado: defaultdict[uuid.UUID, list[tuple[str, Decimal]]] = defaultdict(list)
    for pedido, item, precio in renglones:
        pedidos[pedido.id] = pedido
        ganado[pedido.id].append((item.descripcion, importe_linea(item.cantidad, precio)))

    ordenes: dict[uuid.UUID, OrdenCompraModel] = {}
    for id_pedido, orden in (
        await session.execute(
            select(PreventivaModel.pedido_id, OrdenCompraModel)
            .join(PreventivaModel, PreventivaModel.id == OrdenCompraModel.preventiva_id)
            .where(
                PreventivaModel.pedido_id.in_(pedidos),
                PreventivaModel.anulada.is_(False),
                OrdenCompraModel.proveedor_id == id_proveedor,
                OrdenCompraModel.anulada.is_(False),
            )
        )
    ).tuples():
        ordenes[id_pedido] = orden
    pedido_de = {o.id: id_pedido for id_pedido, o in ordenes.items()}

    falta: dict[uuid.UUID, Decimal] = {}  # por renglón de la orden
    orden_de: dict[uuid.UUID, uuid.UUID] = {}
    ultima: dict[uuid.UUID, date] = {}
    rechazos: list[Rechazo] = []
    for linea in (
        await session.execute(
            select(LineaOrdenCompraModel).where(LineaOrdenCompraModel.orden_id.in_(pedido_de))
        )
    ).scalars():
        falta[linea.id], orden_de[linea.id] = linea.cantidad, linea.orden_id
    for entrega, remito, linea in (
        await session.execute(
            select(LineaRemitoModel, RemitoModel, LineaOrdenCompraModel)
            .join(RemitoModel, RemitoModel.id == LineaRemitoModel.remito_id)
            .join(LineaOrdenCompraModel, LineaOrdenCompraModel.id == LineaRemitoModel.linea_id)
            .where(LineaOrdenCompraModel.orden_id.in_(pedido_de), RemitoModel.anulado.is_(False))
            .order_by(RemitoModel.fecha.desc(), RemitoModel.creado_en.desc())
        )
    ).tuples():
        falta[linea.id] -= entrega.cantidad
        if entrega.cantidad > 0:
            previa = ultima.get(linea.orden_id)
            ultima[linea.orden_id] = max(previa, remito.fecha) if previa else remito.fecha
        if entrega.rechazada > 0:
            pedido = pedidos[pedido_de[linea.orden_id]]
            rechazos.append(
                Rechazo(
                    pedido.id,
                    f"{pedido.numero}/{pedido.anio}",
                    remito.fecha,
                    remito.numero,
                    linea.descripcion,
                    entrega.rechazada,
                    linea.unidad,
                    entrega.motivo_rechazo,
                )
            )
    incompletas = {orden_de[i] for i, cantidad in falta.items() if cantidad > 0}

    hoy = hoy_local(tz)
    ganadas = []
    for id_pedido, pedido in pedidos.items():
        o = ordenes.get(id_pedido)
        mensual = o is not None and o.modalidad == Modalidad.MENSUAL
        completa = ultima.get(o.id) if o is not None and o.id not in incompletas else None
        como, atraso = None, 0
        if o is not None and not mensual:
            como, atraso = cumplimiento(o.entregar_antes, completa, cerrada=o.cerrada, hoy=hoy)
        assert pedido.adjudicado_en is not None  # lo exige el estado adjudicado
        ganadas.append(
            Ganada(
                id_pedido,
                f"{pedido.numero}/{pedido.anio}",
                fecha_local(pedido.adjudicado_en, tz),
                pedido.oficina_solicitante,
                [d for d, _ in ganado[id_pedido]],
                sum((v for _, v in ganado[id_pedido]), CERO),
                f"{o.numero}/{o.anio}" if o is not None else None,
                o.entregar_antes if o is not None else None,
                completa,
                como,
                atraso,
                mensual,
            )
        )
    return FichaProveedor(proveedor, sum((g.importe for g in ganadas), CERO), ganadas, rechazos)
