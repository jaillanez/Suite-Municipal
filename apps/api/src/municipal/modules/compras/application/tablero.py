"""Bandeja, buscador y seguimiento de las compras.

Solo lee. Junta lo que ya registran Compras, Gasto y Tesorería y lo pasa por las mismas reglas
que usan esos módulos, pero de a muchos pedidos por vez (una consulta por tabla, no por pedido).
Cada persona ve los pedidos de los expedientes que puede consultar.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, String, cast, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.asistente.application.circuito import oficinas as oficinas_del_circuito
from municipal.modules.asistente.domain.circuito import (
    EstadoCompra,
    EstadoEtapa,
    Oficinas,
    combinar,
    etapas,
    paso_de_compra,
)
from municipal.modules.asistente.infrastructure.models import (
    ConfiguracionModel as ConfiguracionAsistenteModel,
)
from municipal.modules.compras.application import servicio
from municipal.modules.compras.application.servicio import SinPermisoCompras
from municipal.modules.compras.domain.reglas import (
    CompraInvalida,
    EstadoPedido,
    leer_importe_buscado,
)
from municipal.modules.compras.domain.tablero import ETIQUETA_GRUPO, Grupo, demorado, grupo
from municipal.modules.compras.infrastructure.models import (
    ItemModel,
    PedidoModel,
    PrecioModel,
    PresupuestoModel,
    SolicitudModel,
)
from municipal.modules.contabilidad.infrastructure.models import PartidaModel
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import EstadoExpediente
from municipal.modules.expedientes.infrastructure.models import ExpedienteModel, PaseModel
from municipal.modules.gasto.application import recepcion
from municipal.modules.gasto.application import servicio as gasto
from municipal.modules.gasto.domain.recepcion import EstadoProveedor
from municipal.modules.gasto.domain.recepcion import etapa_actual as etapa_ejecucion
from municipal.modules.gasto.domain.reglas import Paso, ResultadoIntervencion, paso_actual
from municipal.modules.gasto.infrastructure.models import (
    CompromisoModel,
    DecretoModel,
    DictamenModel,
    FacturaModel,
    IntervencionModel,
    PreventivaModel,
)
from municipal.modules.presupuesto.infrastructure.models import NecesidadModel
from municipal.modules.proveedores.infrastructure.models import RubroModel
from municipal.modules.tesoreria.domain.reglas import EstadoLinea
from municipal.modules.tesoreria.domain.reglas import Etapa as EtapaTesoreria
from municipal.modules.tesoreria.domain.reglas import etapa_actual as etapa_tesoreria
from municipal.modules.tesoreria.infrastructure.models import (
    LineaOrdenModel,
    OrdenPagoModel,
    PagoModel,
)
from municipal.shared.domain.tiempo import fecha_local, hoy_local

CERO = Decimal("0.00")
POR_PAGINA = 25


@dataclass(frozen=True, slots=True)
class Filtros:
    texto: str = ""  # número de pedido o expediente, asunto, renglón o proveedor
    oficina: str = ""
    rubro_id: uuid.UUID | None = None
    desde: date | None = None
    hasta: date | None = None
    importe_desde: str = ""
    importe_hasta: str = ""


@dataclass(frozen=True, slots=True)
class Fila:
    pedido: PedidoModel
    expediente: ExpedienteModel
    rubro: str | None
    grupo: Grupo
    etapa: str | None
    paso: str  # qué falta
    paso_oficina: str | None  # quién lo hace
    te_toca: bool
    en_pase_a: str | None
    dias: int  # desde que el expediente llegó a donde está (o se le dio pase)
    demorado: bool
    adjudicado: Decimal | None
    pagado: Decimal
    proveedores: list[str]  # adjudicados


@dataclass(frozen=True, slots=True)
class Resumen:
    grupo: Grupo
    cantidad: int


@dataclass(frozen=True, slots=True)
class Tablero:
    resumen: list[Resumen]
    te_toca: int
    demorados: int
    dias_parado: int | None
    total: int
    pagina: int
    paginas: int
    filas: list[Fila]


@dataclass(slots=True)
class _Montos:
    """Lo registrado de un pedido después de adjudicar."""

    preventiva: PreventivaModel | None = None
    intervenciones: list[IntervencionModel] = field(default_factory=list)
    dictamenes: list[DictamenModel] = field(default_factory=list)
    decreto: DecretoModel | None = None
    facturas: list[FacturaModel] = field(default_factory=list)
    compromisos: list[CompromisoModel] = field(default_factory=list)
    ordenes: list[OrdenPagoModel] = field(default_factory=list)
    concomitantes: list[IntervencionModel] = field(default_factory=list)
    lineas: list[LineaOrdenModel] = field(default_factory=list)
    pagos: list[PagoModel] = field(default_factory=list)


def _patron(texto: str) -> str:
    return "%" + texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _total_adjudicado() -> ColumnElement[Any]:
    """Total adjudicado del pedido (mismo redondeo que `importe_linea`: por renglón, a 2)."""
    return (
        select(func.sum(func.round(ItemModel.cantidad * PrecioModel.precio_unitario, 2)))
        .join(
            PrecioModel,
            (PrecioModel.item_id == ItemModel.id)
            & (PrecioModel.presupuesto_id == ItemModel.presupuesto_adjudicado_id),
        )
        .where(ItemModel.pedido_id == PedidoModel.id)
        .correlate(PedidoModel)
        .scalar_subquery()
    )


def _condiciones(f: Filtros, adjudicado: ColumnElement[Any]) -> list[ColumnElement[bool]]:
    c: list[ColumnElement[bool]] = []
    for palabra in " ".join(f.texto.split())[:100].split():
        # Cada palabra tiene que estar en algún dato: «azúcar secretaría» o «12/2026».
        p = _patron(palabra)
        numero_pedido = cast(PedidoModel.numero, String) + "/" + cast(PedidoModel.anio, String)
        identificacion = (
            cast(ExpedienteModel.numero, String)
            + "-"
            + ExpedienteModel.letra
            + "-"
            + cast(ExpedienteModel.anio, String)
        )
        c.append(
            or_(
                numero_pedido.ilike(p.removeprefix("%"), escape="\\"),
                identificacion.ilike(p.removeprefix("%"), escape="\\"),
                ExpedienteModel.asunto.ilike(p, escape="\\"),
                PedidoModel.justificacion.ilike(p, escape="\\"),
                exists().where(
                    ItemModel.pedido_id == PedidoModel.id,
                    ItemModel.descripcion.ilike(p, escape="\\"),
                ),
                exists().where(
                    PresupuestoModel.pedido_id == PedidoModel.id,
                    PresupuestoModel.proveedor_nombre.ilike(p, escape="\\"),
                ),
            )
        )
    if f.oficina:
        c.append(PedidoModel.oficina_solicitante == f.oficina)
    if f.rubro_id is not None:
        c.append(PedidoModel.rubro_id == f.rubro_id)
    if f.desde is not None:
        c.append(PedidoModel.fecha >= f.desde)
    if f.hasta is not None:
        c.append(PedidoModel.fecha <= f.hasta)
    if f.desde is not None and f.hasta is not None and f.desde > f.hasta:
        raise CompraInvalida("La fecha «desde» no puede ser posterior a «hasta».")
    # El importe de una compra es lo adjudicado y, mientras no haya, lo estimado.
    importe = func.coalesce(adjudicado, PedidoModel.valor_estimado)
    minimo, maximo = leer_importe_buscado(f.importe_desde), leer_importe_buscado(f.importe_hasta)
    if minimo is not None:
        c.append(importe >= minimo)
    if maximo is not None:
        c.append(importe <= maximo)
    return c


async def _todos(session: AsyncSession, modelo: Any, *condiciones: Any, orden: Any) -> list[Any]:
    consulta = select(modelo).where(*condiciones).order_by(orden)
    return list((await session.execute(consulta)).scalars())


async def _registrado(
    session: AsyncSession, ids: Sequence[uuid.UUID]
) -> defaultdict[uuid.UUID, _Montos]:
    """Lo vigente de Gasto y Tesorería de cada pedido (lo anulado no cuenta)."""
    salida: defaultdict[uuid.UUID, _Montos] = defaultdict(_Montos)
    if not ids:
        return salida
    prevs: list[PreventivaModel] = await _todos(
        session,
        PreventivaModel,
        PreventivaModel.pedido_id.in_(ids),
        PreventivaModel.anulada.is_(False),
        orden=PreventivaModel.creada_en,
    )
    if not prevs:
        return salida
    de = {p.id: p.pedido_id for p in prevs}
    for p in prevs:
        salida[p.pedido_id].preventiva = p
    inter: list[IntervencionModel] = await _todos(
        session,
        IntervencionModel,
        IntervencionModel.preventiva_id.in_(de),
        orden=IntervencionModel.creada_en,
    )
    for i in inter:
        if i.caracter == "preventiva":
            salida[de[i.preventiva_id]].intervenciones.append(i)
    for d in await _todos(
        session, DictamenModel, DictamenModel.preventiva_id.in_(de), orden=DictamenModel.creado_en
    ):
        salida[de[d.preventiva_id]].dictamenes.append(d)
    for dec in await _todos(
        session, DecretoModel, DecretoModel.preventiva_id.in_(de), orden=DecretoModel.creado_en
    ):
        salida[de[dec.preventiva_id]].decreto = dec
    for fac in await _todos(
        session,
        FacturaModel,
        FacturaModel.preventiva_id.in_(de),
        FacturaModel.anulada.is_(False),
        orden=FacturaModel.creada_en,
    ):
        salida[de[fac.preventiva_id]].facturas.append(fac)
    for c in await _todos(
        session,
        CompromisoModel,
        CompromisoModel.preventiva_id.in_(de),
        orden=CompromisoModel.creado_en,
    ):
        salida[de[c.preventiva_id]].compromisos.append(c)
    ordenes: list[OrdenPagoModel] = await _todos(
        session,
        OrdenPagoModel,
        OrdenPagoModel.preventiva_id.in_(de),
        OrdenPagoModel.anulada.is_(False),
        orden=OrdenPagoModel.creada_en,
    )
    if not ordenes:
        return salida
    pedido_de_orden = {o.id: de[o.preventiva_id] for o in ordenes}
    for o in ordenes:
        salida[de[o.preventiva_id]].ordenes.append(o)
    for i in inter:
        if i.orden_pago_id in pedido_de_orden:
            salida[pedido_de_orden[i.orden_pago_id]].concomitantes.append(i)
    for linea in await _todos(
        session,
        LineaOrdenModel,
        LineaOrdenModel.orden_pago_id.in_(pedido_de_orden),
        orden=LineaOrdenModel.proveedor_nombre,
    ):
        salida[pedido_de_orden[linea.orden_pago_id]].lineas.append(linea)
    for pago in await _todos(
        session,
        PagoModel,
        PagoModel.orden_pago_id.in_(pedido_de_orden),
        PagoModel.anulado.is_(False),
        orden=PagoModel.creado_en,
    ):
        salida[pedido_de_orden[pago.orden_pago_id]].pagos.append(pago)
    return salida


def _etapa_pago(m: _Montos, compromiso: CompromisoModel) -> str:
    orden = next((o for o in m.ordenes if o.compromiso_id == compromiso.id), None)
    if orden is None:
        return EtapaTesoreria.ORDEN.value
    concomitantes = [i for i in m.concomitantes if i.orden_pago_id == orden.id]
    pagos = {p.linea_id: p for p in m.pagos}
    return etapa_tesoreria(
        hay_orden=True,
        intervencion_favorable=bool(concomitantes)
        and concomitantes[-1].resultado != ResultadoIntervencion.OBSERVADA,
        lineas=[
            EstadoLinea(
                pagada=x.id in pagos,
                con_recibo=x.id in pagos and bool(pagos[x.id].recibo_numero),
            )
            for x in m.lineas
            if x.orden_pago_id == orden.id
        ],
    ).value


def estado_compra(
    pedido: PedidoModel, m: _Montos, proveedores: list[EstadoProveedor]
) -> EstadoCompra:
    """El mismo estado que calculan Gasto y Tesorería para un pedido, con las mismas reglas."""
    if pedido.estado != EstadoPedido.ADJUDICADO:
        return EstadoCompra(pedido.estado, pedido.oficina_solicitante)
    inter, dic = m.intervenciones, m.dictamenes
    paso = paso_actual(
        hay_preventiva=m.preventiva is not None,
        con_factibilidad=m.preventiva is not None and m.preventiva.factibilidad_en is not None,
        ultima_intervencion=ResultadoIntervencion(inter[-1].resultado) if inter else None,
        dictamen_conforme_vigente=bool(
            dic and dic[-1].conforme and (not inter or dic[-1].creado_en > inter[-1].creada_en)
        ),
        hay_decreto=m.decreto is not None,
    )
    ejecucion = tesoreria = None
    if paso == Paso.AUTORIZADO:
        ejecucion, tesoreria = combinar(
            etapa_ejecucion(proveedores, bool(m.compromisos)).value,
            [_etapa_pago(m, c) for c in m.compromisos],
        )
    return EstadoCompra(
        pedido.estado,
        pedido.oficina_solicitante,
        gasto=paso.value,
        ejecucion=ejecucion,
        tesoreria=tesoreria,
    )


async def _filas(
    session: AsyncSession, alcance: Alcance, condiciones: Sequence[Any], limite_dias: int | None
) -> list[Fila]:
    adjudicado = _total_adjudicado()
    consulta = (
        select(PedidoModel, ExpedienteModel, RubroModel.nombre, adjudicado)
        .join(ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id)
        .outerjoin(RubroModel, RubroModel.id == PedidoModel.rubro_id)
        .where(*condiciones)
        .order_by(PedidoModel.actualizado_en.desc(), PedidoModel.id)
    )
    datos = [(p, e, r, t) for p, e, r, t in (await session.execute(consulta)).all()]
    ids = [p.id for p, _, _, _ in datos]
    ofi: Oficinas = await oficinas_del_circuito(session)
    registrado = await _registrado(
        session, [p.id for p, _, _, _ in datos if p.estado == EstadoPedido.ADJUDICADO]
    )
    cotizando: set[uuid.UUID] = set()
    ganadores: defaultdict[uuid.UUID, dict[uuid.UUID, str]] = defaultdict(dict)
    pendientes: dict[uuid.UUID, tuple[str, datetime]] = {}
    if ids:
        # También cotiza el que ya pidió precios, aunque nadie haya contestado.
        cotizando = set(
            (
                await session.execute(
                    select(PresupuestoModel.pedido_id)
                    .where(PresupuestoModel.pedido_id.in_(ids))
                    .union(
                        select(SolicitudModel.pedido_id).where(SolicitudModel.pedido_id.in_(ids))
                    )
                )
            ).scalars()
        )
        for pid, prov, nombre in (
            await session.execute(
                select(
                    ItemModel.pedido_id,
                    PresupuestoModel.proveedor_id,
                    PresupuestoModel.proveedor_nombre,
                )
                .join(PresupuestoModel, PresupuestoModel.id == ItemModel.presupuesto_adjudicado_id)
                .where(ItemModel.pedido_id.in_(ids))
                .distinct()
                .order_by(PresupuestoModel.proveedor_nombre)
            )
        ).all():
            ganadores[pid][prov] = nombre
        for exp_id, hacia, enviado in (
            await session.execute(
                select(
                    PaseModel.expediente_id, PaseModel.hacia_oficina, PaseModel.enviado_en
                ).where(
                    PaseModel.expediente_id.in_([e.id for _, e, _, _ in datos]),
                    PaseModel.recibido_en.is_(None),
                    PaseModel.anulado_en.is_(None),
                )
            )
        ).all():
            pendientes[exp_id] = (hacia, enviado)

    tz = get_settings().municipio_timezone
    hoy = hoy_local(tz)
    entregas = await recepcion.estados(
        session,
        {
            m.preventiva.id: list(ganadores[id_pedido])
            for id_pedido, m in registrado.items()
            if m.preventiva is not None and m.decreto is not None
        },
    )
    salida: list[Fila] = []
    for p, e, rubro, total in datos:
        m = registrado[p.id]
        estado = estado_compra(
            p, m, entregas.get(m.preventiva.id, []) if m.preventiva is not None else []
        )
        paso = paso_de_compra(estado, ofi)
        pase = pendientes.get(e.id)
        activo = e.estado in (EstadoExpediente.EN_OFICINA, EstadoExpediente.EN_PASE)
        g = grupo(
            estado=p.estado,
            en_compras=pase is None and e.oficina_actual == ofi.compras,
            hay_presupuestos=p.id in cotizando,
            etapa=paso.etapa,
            ejecucion=estado.ejecucion,
            archivado=e.estado == EstadoExpediente.ARCHIVADO,
        )
        donde = pase[0] if pase else e.oficina_actual
        dias = max(0, (hoy - fecha_local(pase[1] if pase else e.llego_en, tz)).days)
        salida.append(
            Fila(
                pedido=p,
                expediente=e,
                rubro=rubro,
                grupo=g,
                etapa=paso.etapa,
                paso="Tiene que llegar a Compras para cotizar"
                if g == Grupo.EN_CAMINO
                else paso.texto,
                paso_oficina=paso.oficina,
                te_toca=activo and g != Grupo.TERMINADA and donde in alcance.oficinas,
                en_pase_a=pase[0] if pase else None,
                dias=dias,
                demorado=activo and demorado(g, dias, limite_dias),
                adjudicado=total if p.estado == EstadoPedido.ADJUDICADO else None,
                pagado=sum((x.importe for x in m.pagos), CERO),
                proveedores=list(ganadores[p.id].values()),
            )
        )
    return salida


async def _dias_parado(session: AsyncSession) -> int | None:
    cfg = await session.get(ConfiguracionAsistenteModel, 1)
    return cfg.dias_parado if cfg else None


async def tablero(
    session: AsyncSession,
    alcance: Alcance,
    filtros: Filtros,
    *,
    ver: str = "",
    pagina: int = 1,
) -> Tablero:
    """`ver`: un grupo, «te_toca», «demorados» o vacío (todos). Los números de arriba cuentan todo
    lo que cumple los filtros, sin importar qué grupo se esté mirando."""
    if not alcance.participa:
        raise SinPermisoCompras(expedientes.SIN_ACCESO)
    if ver and ver not in {"te_toca", "demorados"} and ver not in {g.value for g in Grupo}:
        raise CompraInvalida("Ese grupo de compras no existe.")
    condiciones = _condiciones(filtros, _total_adjudicado())
    visibles = expedientes.condicion_visibles(alcance)
    if visibles is not None:
        condiciones.append(visibles)
    limite = await _dias_parado(session)
    todas = await _filas(session, alcance, condiciones, limite)
    cuenta = {g: 0 for g in Grupo}
    for f in todas:
        cuenta[f.grupo] += 1
    if ver == "te_toca":
        elegidas = [f for f in todas if f.te_toca]
    elif ver == "demorados":
        elegidas = [f for f in todas if f.demorado]
    elif ver:
        elegidas = [f for f in todas if f.grupo == ver]
    else:
        elegidas = todas
    if ver:  # una bandeja se atiende por lo que más espera
        elegidas = sorted(elegidas, key=lambda f: -f.dias)
    paginas = max(1, -(-len(elegidas) // POR_PAGINA))
    pagina = min(max(1, pagina), paginas)
    return Tablero(
        resumen=[Resumen(g, n) for g, n in cuenta.items()],
        te_toca=sum(f.te_toca for f in todas),
        demorados=sum(f.demorado for f in todas),
        dias_parado=limite,
        total=len(elegidas),
        pagina=pagina,
        paginas=paginas,
        filas=elegidas[(pagina - 1) * POR_PAGINA : pagina * POR_PAGINA],
    )


@dataclass(frozen=True, slots=True)
class Seguimiento:
    """Una compra de punta a punta: recorrido, importes y su relación con el presupuesto."""

    fila: Fila
    etapas: list[tuple[str, str, EstadoEtapa]]
    preventiva: Decimal | None
    facturado: Decimal
    ordenado: Decimal | None
    retenido: Decimal
    necesidad: NecesidadModel | None
    partida: PartidaModel | None
    credito_vigente: Decimal | None  # None: la partida no tiene crédito cargado este año
    saldo: Decimal | None


async def seguimiento(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> Seguimiento:
    d = await servicio.detalle(session, alcance, id_pedido)  # controla que lo pueda ver
    p = d.pedido
    fila = (await _filas(session, alcance, [PedidoModel.id == p.id], await _dias_parado(session)))[
        0
    ]
    m = (await _registrado(session, [p.id]))[p.id]
    partida = await session.get(PartidaModel, p.partida_codigo) if p.partida_codigo else None
    credito = saldo = None
    if partida is not None:
        saldos = await gasto.saldos(session, alcance, anio=p.anio, partidas=[partida.codigo])
        if saldos:
            credito, saldo = saldos[0].credito_vigente, saldos[0].saldo
    return Seguimiento(
        fila=fila,
        etapas=etapas(fila.etapa),
        preventiva=m.preventiva.importe if m.preventiva else None,
        facturado=sum((f.importe for f in m.facturas), CERO),
        ordenado=sum((o.importe for o in m.ordenes), CERO) if m.ordenes else None,
        retenido=sum((x.retenciones for x in m.pagos), CERO),
        necesidad=await session.get(NecesidadModel, p.necesidad_id) if p.necesidad_id else None,
        partida=partida,
        credito_vigente=credito,
        saldo=saldo,
    )


__all__ = [
    "ETIQUETA_GRUPO",
    "Filtros",
    "Seguimiento",
    "Tablero",
    "seguimiento",
    "tablero",
]
