"""API de compras: artículos, pedido, presupuestos y cuadro comparativo.

Los permisos se controlan en la capa de aplicación (``servicio``); acá solo se traducen sus errores.
Cantidades, precios e importes viajan como texto decimal (nunca float).
"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.compras.application import servicio
from municipal.modules.compras.application.servicio import (
    ArchivoRecibido,
    DatosPedido,
    NoExiste,
    Repetido,
    SinPermisoCompras,
)
from municipal.modules.compras.domain.cotizacion import Condiciones, Origen
from municipal.modules.compras.domain.reglas import (
    ETIQUETA_ESTADO,
    CompraInvalida,
    EstadoPedido,
    importe_linea,
)
from municipal.modules.compras.infrastructure.models import ArticuloModel, PresupuestoModel
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/compras", tags=["compras"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
# Base64 agranda el archivo un tercio; el tamaño real se controla después de decodificar.
MAX_BASE64 = 64 * 1024 * 1024
ERRORES = (NoExiste, SinPermisoCompras, CompraInvalida, Repetido)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoCompras):
        return HTTPException(403, str(exc))
    if isinstance(exc, Repetido):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


# --- Acceso y configuración --------------------------------------------------------------------


class AccesoOut(BaseModel):
    participa: bool  # integra una oficina o consulta expedientes
    oficina_compras: str
    es_compras: bool
    configura: bool
    max_presupuestos: int
    datos_obligatorios: list[str]
    invitar_por_correo: bool
    dias_repetidos: int | None
    aviso_suba_pct: int | None


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await servicio.acceso(session, alcance)
    return AccesoOut(
        participa=alcance.participa,
        oficina_compras=a.oficina_compras,
        es_compras=a.es_compras,
        configura=a.configura,
        max_presupuestos=a.max_presupuestos,
        datos_obligatorios=a.datos_obligatorios,
        invitar_por_correo=a.invitar_por_correo,
        dias_repetidos=a.dias_repetidos,
        aviso_suba_pct=a.aviso_suba_pct,
    )


class ConfiguracionIn(BaseModel):
    oficina_compras: str = Field(max_length=12)
    max_presupuestos: int
    # Datos que se exigen para confirmar un pedido; ausente = no se cambian.
    datos_obligatorios: list[str] | None = Field(default=None, max_length=20)
    invitar_por_correo: bool | None = None  # ausente = no se cambia
    dias_repetidos: int | None = None  # ausente = no se cambia; null = no avisar
    aviso_suba_pct: int | None = None  # ausente = no se cambia; null = no avisar


@router.put("/configuracion", response_model=AccesoOut)
async def configurar(
    cuerpo: ConfiguracionIn, alcance: AlcanceDep, session: SessionDep
) -> AccesoOut:
    try:
        await servicio.actualizar_configuracion(
            session,
            alcance,
            oficina_compras=cuerpo.oficina_compras,
            max_presupuestos=cuerpo.max_presupuestos,
            datos_obligatorios=cuerpo.datos_obligatorios,
            invitar_por_correo=cuerpo.invitar_por_correo,
            dias_repetidos=cuerpo.dias_repetidos,
            cambia_repetidos="dias_repetidos" in cuerpo.model_fields_set,
            aviso_suba_pct=cuerpo.aviso_suba_pct,
            cambia_suba="aviso_suba_pct" in cuerpo.model_fields_set,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await acceso(alcance, session)


# --- Artículos ---------------------------------------------------------------------------------


class ArticuloOut(BaseModel):
    id: uuid.UUID
    codigo: str
    descripcion: str
    unidad: str
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


def _articulo(a: ArticuloModel) -> ArticuloOut:
    return ArticuloOut(
        id=a.id,
        codigo=a.codigo,
        descripcion=a.descripcion,
        unidad=a.unidad,
        activo=a.activo,
        actualizado_en=a.actualizado_en,
        actualizado_por=a.actualizado_por,
    )


@router.get("/articulos", response_model=list[ArticuloOut])
async def articulos(
    _actor: ActorDep, session: SessionDep, q: str = "", activos: bool = False
) -> list[ArticuloOut]:
    filas = await servicio.listar_articulos(session, consulta=q[:100], solo_activos=activos)
    return [_articulo(a) for a in filas]


class ArticuloNuevoIn(BaseModel):
    codigo: str = Field(max_length=40)
    descripcion: str = Field(max_length=400)
    unidad: str = Field(max_length=80)


@router.post("/articulos", response_model=ArticuloOut, status_code=201)
async def crear_articulo(
    cuerpo: ArticuloNuevoIn, alcance: AlcanceDep, session: SessionDep
) -> ArticuloOut:
    try:
        return _articulo(
            await servicio.crear_articulo(
                session,
                alcance,
                codigo=cuerpo.codigo,
                descripcion=cuerpo.descripcion,
                unidad=cuerpo.unidad,
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class ArticuloCambioIn(BaseModel):
    descripcion: str = Field(max_length=400)
    unidad: str = Field(max_length=80)
    activo: bool


@router.put("/articulos/{id_articulo}", response_model=ArticuloOut)
async def actualizar_articulo(
    id_articulo: uuid.UUID, cuerpo: ArticuloCambioIn, alcance: AlcanceDep, session: SessionDep
) -> ArticuloOut:
    try:
        return _articulo(
            await servicio.actualizar_articulo(
                session,
                alcance,
                id_articulo,
                descripcion=cuerpo.descripcion,
                unidad=cuerpo.unidad,
                activo=cuerpo.activo,
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class ProveedorOut(BaseModel):
    id: uuid.UUID
    razon_social: str
    nombre_fantasia: str
    cuit: str


@router.get("/proveedores", response_model=list[ProveedorOut])
async def proveedores(alcance: AlcanceDep, session: SessionDep, q: str = "") -> list[ProveedorOut]:
    """Proveedores inscriptos, para elegir al cargar un presupuesto (solo Compras)."""
    try:
        filas = await servicio.proveedores_inscriptos(session, alcance, consulta=q[:100])
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        ProveedorOut(
            id=p.id, razon_social=p.razon_social, nombre_fantasia=p.nombre_fantasia, cuit=p.cuit
        )
        for p in filas
    ]


# --- Pedidos -----------------------------------------------------------------------------------


class PedidoResumen(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    expediente_id: uuid.UUID
    expediente: str
    asunto: str
    oficina_solicitante: str
    oficina_destino: str
    expediente_en: str  # oficina donde está el expediente ahora
    fecha: date
    estado: EstadoPedido
    estado_etiqueta: str
    actualizado_en: datetime


@router.get("/pedidos", response_model=list[PedidoResumen])
async def pedidos(
    alcance: AlcanceDep, session: SessionDep, estado: str = ""
) -> list[PedidoResumen]:
    try:
        filas = await servicio.listar_pedidos(session, alcance, estado=estado[:20])
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        PedidoResumen(
            id=p.id,
            numero=p.numero,
            anio=p.anio,
            expediente_id=e.id,
            expediente=identificacion(e.numero, e.letra, e.anio),
            asunto=e.asunto,
            oficina_solicitante=p.oficina_solicitante,
            oficina_destino=p.oficina_destino,
            expediente_en=e.oficina_actual,
            fecha=p.fecha,
            estado=EstadoPedido(p.estado),
            estado_etiqueta=ETIQUETA_ESTADO[EstadoPedido(p.estado)],
            actualizado_en=p.actualizado_en,
        )
        for p, e in filas
    ]


class PedidoDeExpedienteOut(BaseModel):
    pedido_id: uuid.UUID | None


@router.get("/expedientes/{id_expediente}", response_model=PedidoDeExpedienteOut)
async def pedido_de_expediente(
    id_expediente: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> PedidoDeExpedienteOut:
    try:
        p = await servicio.pedido_de_expediente(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PedidoDeExpedienteOut(pedido_id=p.id if p else None)


class ItemOut(BaseModel):
    id: uuid.UUID
    orden: int
    descripcion: str
    cantidad: Decimal
    unidad: str
    articulo: ArticuloOut | None
    menor_precio: Decimal | None
    importe_menor: Decimal | None
    con_menor_precio: list[uuid.UUID]
    adjudicado_a: uuid.UUID | None
    importe_adjudicado: Decimal | None
    motivo_adjudicacion: str
    desierto: bool


class PresupuestoOut(BaseModel):
    id: uuid.UUID
    columna: int
    proveedor_id: uuid.UUID
    proveedor_nombre: str
    fecha: date
    valido_hasta: date | None
    plazo_entrega: str
    forma_pago: str
    archivo: str | None  # nombre del presupuesto original
    del_proveedor: bool  # lo cargó el proveedor con su enlace
    avisos: list[str]
    cargado_por: str
    precios: dict[uuid.UUID, Decimal]  # por ítem
    total_cotizado: Decimal
    total_adjudicado: Decimal


class AccionesPedidoOut(BaseModel):
    editar: bool
    confirmar: bool
    cotizar: bool
    adjudicar: bool
    reabrir: bool


class PedidoOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    expediente_id: uuid.UUID
    expediente: str
    asunto: str
    expediente_en: str
    oficina_solicitante: str
    oficina_destino: str
    observaciones: str
    justificacion: str
    lugar_entrega: str
    valor_estimado: Decimal | None
    fecha_necesaria: date | None
    rubro_id: uuid.UUID | None
    rubro: str | None
    partida_codigo: str | None
    necesidad_id: uuid.UUID | None
    faltan: list[str]  # datos obligatorios sin cargar (solo en preparación)
    estado: EstadoPedido
    estado_etiqueta: str
    creado_por: str
    confirmado_por: str | None
    confirmado_en: datetime | None
    adjudicado_por: str | None
    adjudicado_en: datetime | None
    items: list[ItemOut]
    presupuestos: list[PresupuestoOut]
    recepcion_hasta: datetime | None  # plazo de presupuestos todavía abierto
    total_menor_precio: Decimal
    total_adjudicado: Decimal
    acciones: AccionesPedidoOut


def _salida(d: servicio.DetallePedido) -> PedidoOut:
    p, e = d.pedido, d.expediente
    estado = EstadoPedido(p.estado)
    items_out: list[ItemOut] = []
    for i in d.items:
        linea = d.cuadro.lineas[i.id]
        adj = i.presupuesto_adjudicado_id
        art = d.articulos.get(i.articulo_id) if i.articulo_id else None
        items_out.append(
            ItemOut(
                id=i.id,
                orden=i.orden,
                descripcion=i.descripcion,
                cantidad=i.cantidad,
                unidad=i.unidad,
                articulo=_articulo(art) if art else None,
                menor_precio=linea.menor_precio,
                importe_menor=linea.importe_menor,
                con_menor_precio=list(linea.con_menor_precio),
                adjudicado_a=adj,
                importe_adjudicado=importe_linea(i.cantidad, d.precios[(adj, i.id)])
                if adj is not None and (adj, i.id) in d.precios
                else None,
                motivo_adjudicacion=i.motivo_adjudicacion,
                desierto=i.desierto,
            )
        )

    def _pres(x: PresupuestoModel) -> PresupuestoOut:
        return PresupuestoOut(
            id=x.id,
            columna=x.columna,
            proveedor_id=x.proveedor_id,
            proveedor_nombre=x.proveedor_nombre,
            fecha=x.fecha,
            valido_hasta=x.valido_hasta,
            plazo_entrega=x.plazo_entrega,
            forma_pago=x.forma_pago,
            archivo=d.archivos.get(x.id),
            del_proveedor=x.origen == Origen.PROVEEDOR,
            avisos=d.avisos.get(x.id, []),
            cargado_por=x.cargado_por,
            precios={item: v for (pres, item), v in d.precios.items() if pres == x.id},
            total_cotizado=d.cuadro.total_por_presupuesto.get(x.id, Decimal("0.00")),
            total_adjudicado=d.adjudicado_por_presupuesto.get(x.id, Decimal("0.00")),
        )

    cotizar = d.puede_cotizar and estado == EstadoPedido.CONFIRMADO
    return PedidoOut(
        id=p.id,
        numero=p.numero,
        anio=p.anio,
        fecha=p.fecha,
        expediente_id=e.id,
        expediente=identificacion(e.numero, e.letra, e.anio),
        asunto=e.asunto,
        expediente_en=e.oficina_actual,
        oficina_solicitante=p.oficina_solicitante,
        oficina_destino=p.oficina_destino,
        observaciones=p.observaciones,
        justificacion=p.justificacion,
        lugar_entrega=p.lugar_entrega,
        valor_estimado=p.valor_estimado,
        fecha_necesaria=p.fecha_necesaria,
        rubro_id=p.rubro_id,
        rubro=d.rubro,
        partida_codigo=p.partida_codigo,
        necesidad_id=p.necesidad_id,
        faltan=d.faltan,
        estado=estado,
        estado_etiqueta=ETIQUETA_ESTADO[estado],
        creado_por=p.creado_por,
        confirmado_por=p.confirmado_por,
        confirmado_en=p.confirmado_en,
        adjudicado_por=p.adjudicado_por,
        adjudicado_en=p.adjudicado_en,
        items=items_out,
        presupuestos=[_pres(x) for x in d.presupuestos],
        recepcion_hasta=d.recepcion_hasta,
        total_menor_precio=d.cuadro.total_menor_precio,
        total_adjudicado=sum(d.adjudicado_por_presupuesto.values(), Decimal("0.00")),
        acciones=AccionesPedidoOut(
            editar=d.puede_editar,
            confirmar=d.puede_editar and bool(d.items) and not d.faltan,
            cotizar=cotizar,
            adjudicar=cotizar and bool(d.presupuestos) and d.recepcion_hasta is None,
            reabrir=d.puede_cotizar and estado == EstadoPedido.ADJUDICADO,
        ),
    )


async def _respuesta(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> PedidoOut:
    return _salida(await servicio.detalle(session, alcance, id_pedido))


class DatosPedidoIn(BaseModel):
    oficina_destino: str = Field(max_length=12)
    observaciones: str = Field(default="", max_length=4000)
    justificacion: str = Field(default="", max_length=4000)
    lugar_entrega: str = Field(default="", max_length=400)
    valor_estimado: str = Field(default="", max_length=40)  # texto decimal; vacío = sin dato
    fecha_necesaria: date | None = None
    rubro_id: uuid.UUID | None = None
    partida_codigo: str | None = Field(default=None, max_length=11)
    necesidad_id: uuid.UUID | None = None

    def datos(self) -> DatosPedido:
        return DatosPedido(**self.model_dump(include=set(DatosPedidoIn.model_fields)))


class PedidoNuevoIn(DatosPedidoIn):
    expediente_id: uuid.UUID


@router.post("/pedidos", response_model=PedidoOut, status_code=201)
async def crear_pedido(
    cuerpo: PedidoNuevoIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    try:
        p = await servicio.crear_pedido(
            session,
            alcance,
            id_expediente=cuerpo.expediente_id,
            datos=cuerpo.datos(),
        )
        return await _respuesta(session, alcance, p.id)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.get("/pedidos/{id_pedido}", response_model=PedidoOut)
async def ver_pedido(id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> PedidoOut:
    try:
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/pedidos/{id_pedido}", response_model=PedidoOut)
async def actualizar_pedido(
    id_pedido: uuid.UUID, cuerpo: DatosPedidoIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    try:
        await servicio.actualizar_pedido(
            session,
            alcance,
            id_pedido,
            datos=cuerpo.datos(),
        )
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


class ItemIn(BaseModel):
    descripcion: str = Field(max_length=600)
    cantidad: str = Field(max_length=30)
    unidad: str = Field(max_length=80)


@router.post("/pedidos/{id_pedido}/items", response_model=PedidoOut, status_code=201)
async def agregar_item(
    id_pedido: uuid.UUID, cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    try:
        await servicio.agregar_item(
            session,
            alcance,
            id_pedido,
            descripcion=cuerpo.descripcion,
            cantidad=cuerpo.cantidad,
            unidad=cuerpo.unidad,
        )
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/pedidos/{id_pedido}/items/{id_item}", response_model=PedidoOut)
async def actualizar_item(
    id_pedido: uuid.UUID,
    id_item: uuid.UUID,
    cuerpo: ItemIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> PedidoOut:
    try:
        await servicio.actualizar_item(
            session,
            alcance,
            id_pedido,
            id_item,
            descripcion=cuerpo.descripcion,
            cantidad=cuerpo.cantidad,
            unidad=cuerpo.unidad,
        )
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.delete("/pedidos/{id_pedido}/items/{id_item}", status_code=204)
async def quitar_item(
    id_pedido: uuid.UUID, id_item: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        await servicio.quitar_item(session, alcance, id_pedido, id_item)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


class FojasIn(BaseModel):
    fojas: int = 1


@router.post("/pedidos/{id_pedido}/confirmar", response_model=PedidoOut)
async def confirmar(
    id_pedido: uuid.UUID, cuerpo: FojasIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    try:
        await servicio.confirmar_pedido(session, alcance, id_pedido, fojas=cuerpo.fojas)
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


class ArticuloItemIn(BaseModel):
    articulo_id: uuid.UUID | None


@router.put("/pedidos/{id_pedido}/items/{id_item}/articulo", response_model=PedidoOut)
async def asignar_articulo(
    id_pedido: uuid.UUID,
    id_item: uuid.UUID,
    cuerpo: ArticuloItemIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> PedidoOut:
    try:
        await servicio.asignar_articulo(
            session, alcance, id_pedido, id_item, id_articulo=cuerpo.articulo_id
        )
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


class ArchivoIn(BaseModel):
    nombre: str = Field(max_length=300)
    contenido_base64: str = Field(max_length=MAX_BASE64)

    def recibido(self) -> ArchivoRecibido:
        try:
            return ArchivoRecibido(
                self.nombre, base64.b64decode(self.contenido_base64, validate=True)
            )
        except (binascii.Error, ValueError) as exc:
            raise CompraInvalida("El archivo llegó dañado. Volvé a adjuntarlo.") from exc


class PresupuestoCambioIn(BaseModel):
    fecha: date
    # Precio unitario por ítem (texto decimal); vacío o ausente = no lo cotizó.
    precios: dict[uuid.UUID, str] = Field(max_length=200)
    valido_hasta: date | None = None
    plazo_entrega: str = Field(default="", max_length=400)
    forma_pago: str = Field(default="", max_length=400)
    archivo: ArchivoIn | None = None  # al corregir, ausente = queda el que estaba

    def condiciones(self) -> Condiciones:
        return Condiciones(self.valido_hasta, self.plazo_entrega, self.forma_pago)


class PresupuestoIn(PresupuestoCambioIn):
    proveedor_id: uuid.UUID


@router.post("/pedidos/{id_pedido}/presupuestos", response_model=PedidoOut, status_code=201)
async def cargar_presupuesto(
    id_pedido: uuid.UUID, cuerpo: PresupuestoIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    try:
        await servicio.cargar_presupuesto(
            session,
            alcance,
            id_pedido,
            id_proveedor=cuerpo.proveedor_id,
            fecha=cuerpo.fecha,
            precios={k: v[:30] for k, v in cuerpo.precios.items()},
            condiciones=cuerpo.condiciones(),
            archivo=cuerpo.archivo.recibido() if cuerpo.archivo else None,
        )
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/pedidos/{id_pedido}/presupuestos/{id_presupuesto}", response_model=PedidoOut)
async def corregir_presupuesto(
    id_pedido: uuid.UUID,
    id_presupuesto: uuid.UUID,
    cuerpo: PresupuestoCambioIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> PedidoOut:
    try:
        await servicio.corregir_presupuesto(
            session,
            alcance,
            id_pedido,
            id_presupuesto,
            fecha=cuerpo.fecha,
            precios={k: v[:30] for k, v in cuerpo.precios.items()},
            condiciones=cuerpo.condiciones(),
            archivo=cuerpo.archivo.recibido() if cuerpo.archivo else None,
        )
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.delete("/pedidos/{id_pedido}/presupuestos/{id_presupuesto}", status_code=204)
async def quitar_presupuesto(
    id_pedido: uuid.UUID, id_presupuesto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        await servicio.quitar_presupuesto(session, alcance, id_pedido, id_presupuesto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


@router.get("/pedidos/{id_pedido}/presupuestos/{id_presupuesto}/archivo")
async def archivo_presupuesto(
    id_pedido: uuid.UUID, id_presupuesto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        a = await servicio.archivo_presupuesto(session, alcance, id_pedido, id_presupuesto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return responder_archivo(a.nombre, a.tipo, a.contenido)


def responder_archivo(nombre: str, tipo: str, contenido: bytes) -> Response:
    # Solo ASCII en el encabezado; el nombre completo se ve en la pantalla.
    simple = nombre.encode("ascii", "ignore").decode().replace('"', "") or "archivo"
    return Response(
        content=contenido,
        media_type=tipo,
        headers={
            "Content-Disposition": f'inline; filename="{simple}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


class EleccionIn(BaseModel):
    presupuesto_id: uuid.UUID | None = None  # vacío = el de menor precio
    motivo: str = Field(default="", max_length=2000)


class AdjudicarIn(BaseModel):
    elecciones: dict[uuid.UUID, EleccionIn] = Field(default_factory=dict, max_length=200)
    desiertos: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    # Si la compra no cumple algo de lo que pide su tipo de contratación.
    motivo_tipo: str = Field(default="", max_length=2000)
    fojas: int = 1


@router.post("/pedidos/{id_pedido}/adjudicar", response_model=PedidoOut)
async def adjudicar(
    id_pedido: uuid.UUID, cuerpo: AdjudicarIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    try:
        await servicio.adjudicar(
            session,
            alcance,
            id_pedido,
            elecciones={k: (v.presupuesto_id, v.motivo) for k, v in cuerpo.elecciones.items()},
            desiertos=set(cuerpo.desiertos),
            motivo_tipo=cuerpo.motivo_tipo,
            fojas=cuerpo.fojas,
        )
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)


@router.post("/pedidos/{id_pedido}/reabrir", response_model=PedidoOut)
async def reabrir(
    id_pedido: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    try:
        await servicio.reabrir(session, alcance, id_pedido, motivo=cuerpo.motivo)
        return await _respuesta(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc


class ResumenOut(BaseModel):
    para_cotizar: int


@router.get("/resumen", response_model=ResumenOut)
async def resumen(alcance: AlcanceDep, session: SessionDep) -> ResumenOut:
    return ResumenOut(para_cotizar=await servicio.contar_pendientes_compras(session, alcance))
