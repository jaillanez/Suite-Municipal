"""API del pedido de precios: la parte de Compras y la pública, que usa el proveedor con su enlace.

La parte pública nunca devuelve precios ni el valor estimado del pedido.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from municipal.config import Settings, get_settings
from municipal.modules.compras.api.rutas import (
    ERRORES,
    AlcanceDep,
    ArchivoIn,
    SessionDep,
    _error,
    responder_archivo,
)
from municipal.modules.compras.application import cotizacion as servicio
from municipal.modules.compras.domain.cotizacion import (
    ETIQUETA_RESPUESTA,
    Condiciones,
    Origen,
    Respuesta,
)
from municipal.shared.infrastructure.correo import Correo, get_correo

router = APIRouter(prefix="/api/v1/compras/pedidos/{id_pedido}/cotizacion", tags=["compras"])
router_publico = APIRouter(prefix="/api/v1/publico/cotizaciones", tags=["cotizaciones (público)"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
CorreoDep = Annotated[Correo, Depends(get_correo)]
ENLACE_INVALIDO = (
    "El enlace no es válido o fue reemplazado por otro. Pedile uno nuevo a la oficina de Compras."
)


# --- Compras -----------------------------------------------------------------------------------


class SolicitudOut(BaseModel):
    cierre_en: datetime
    abierta: bool
    condiciones: str
    creada_en: datetime
    creada_por: str


class InvitadoOut(BaseModel):
    id: uuid.UUID
    proveedor_id: uuid.UUID
    proveedor_nombre: str
    respuesta: Respuesta
    respuesta_etiqueta: str
    respondio_en: datetime | None
    con_enlace: bool  # contestó con su enlace
    motivo: str  # de no cotizar
    enlace_en: datetime | None
    enviada_en: datetime | None


class InvitableOut(BaseModel):
    id: uuid.UUID
    razon_social: str
    nombre_fantasia: str
    del_rubro: bool
    avisos: list[str]


class CotizacionOut(BaseModel):
    solicitud: SolicitudOut | None
    invitados: list[InvitadoOut]
    invitables: list[InvitableOut]
    puede: bool
    por_correo: bool


def _invitado(i: servicio.Invitado) -> InvitadoOut:
    f, p = i.invitacion, i.presupuesto
    return InvitadoOut(
        id=f.id,
        proveedor_id=f.proveedor_id,
        proveedor_nombre=f.proveedor_nombre,
        respuesta=i.respuesta,
        respuesta_etiqueta=ETIQUETA_RESPUESTA[i.respuesta],
        respondio_en=p.cargado_en if p is not None else f.no_cotiza_en,
        con_enlace=p is not None and p.origen == Origen.PROVEEDOR,
        motivo=f.no_cotiza_motivo,
        enlace_en=f.enlace_en,
        enviada_en=f.enviada_en,
    )


@router.get("", response_model=CotizacionOut)
async def consultar(
    id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> CotizacionOut:
    try:
        c = await servicio.consultar(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc
    s = c.solicitud
    return CotizacionOut(
        solicitud=SolicitudOut(
            cierre_en=s.cierre_en,
            abierta=c.abierta,
            condiciones=s.condiciones,
            creada_en=s.creada_en,
            creada_por=s.creada_por,
        )
        if s is not None
        else None,
        invitados=[_invitado(i) for i in c.invitados],
        invitables=[
            InvitableOut(
                id=i.proveedor.id,
                razon_social=i.proveedor.razon_social,
                nombre_fantasia=i.proveedor.nombre_fantasia,
                del_rubro=i.del_rubro,
                avisos=i.avisos,
            )
            for i in c.invitables
        ],
        puede=c.puede,
        por_correo=c.por_correo,
    )


class PedirPreciosIn(BaseModel):
    cierre: datetime  # sin zona = hora del municipio
    condiciones: str = Field(default="", max_length=4000)
    proveedores: list[uuid.UUID] = Field(default_factory=list, max_length=50)


@router.put("", response_model=CotizacionOut)
async def pedir_precios(
    id_pedido: uuid.UUID,
    cuerpo: PedirPreciosIn,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
) -> CotizacionOut:
    cierre = cuerpo.cierre
    if cierre.tzinfo is None:
        cierre = cierre.replace(tzinfo=ZoneInfo(cfg.municipio_timezone))
    try:
        await servicio.pedir_precios(
            session,
            alcance,
            id_pedido,
            cierre=cierre,
            condiciones=cuerpo.condiciones,
            proveedores=cuerpo.proveedores,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await consultar(id_pedido, alcance, session)


@router.delete("/invitados/{id_invitacion}", status_code=204)
async def quitar_invitado(
    id_pedido: uuid.UUID, id_invitacion: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        await servicio.quitar_invitado(session, alcance, id_pedido, id_invitacion)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


class NoCotizaIn(BaseModel):
    motivo: str = Field(default="", max_length=1000)


@router.post("/invitados/{id_invitacion}/no-cotiza", response_model=CotizacionOut)
async def anotar_no_cotiza(
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID,
    cuerpo: NoCotizaIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> CotizacionOut:
    try:
        await servicio.anotar_no_cotiza(
            session, alcance, id_pedido, id_invitacion, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await consultar(id_pedido, alcance, session)


class EnlaceOut(BaseModel):
    enlace: str


@router.post("/invitados/{id_invitacion}/enlace", response_model=EnlaceOut)
async def generar_enlace(
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    respuesta: Response,
) -> EnlaceOut:
    try:
        enlace = await servicio.generar_enlace(session, cfg, alcance, id_pedido, id_invitacion)
    except ERRORES as exc:
        raise _error(exc) from exc
    respuesta.headers["Cache-Control"] = "no-store"
    return EnlaceOut(enlace=enlace)


@router.post("/invitados/{id_invitacion}/correo", response_model=CotizacionOut)
async def mandar_correo(
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> CotizacionOut:
    try:
        mensaje = await servicio.preparar_correo(session, cfg, alcance, id_pedido, id_invitacion)
    except ERRORES as exc:
        raise _error(exc) from exc
    if not await run_in_threadpool(correo.enviar, mensaje):
        raise HTTPException(
            503, "No pudimos mandar el correo. Probá de nuevo o copiá el enlace y mandalo vos."
        )
    await servicio.marcar_enviada(session, id_invitacion)
    return await consultar(id_pedido, alcance, session)


@router.get("/pdf")
async def pdf(
    id_pedido: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    invitado: uuid.UUID | None = None,
) -> Response:
    try:
        nombre, contenido = await servicio.pdf(session, cfg, alcance, id_pedido, invitado)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


# --- Proveedor, con su enlace --------------------------------------------------------------------


class RenglonOut(BaseModel):
    id: uuid.UUID
    orden: int
    descripcion: str
    cantidad: Decimal
    unidad: str


class PliegoPublicoOut(BaseModel):
    id: uuid.UUID
    descripcion: str


class PedidoPublicoOut(BaseModel):
    numero: str
    proveedor: str
    cierre_en: datetime
    abierta: bool
    condiciones: str
    lugar_entrega: str
    fecha_necesaria: date | None
    items: list[RenglonOut]
    presentado_en: datetime | None
    cargado_por_compras: bool
    no_cotiza: bool
    pliegos: list[PliegoPublicoOut]
    archivo_max_mb: int


@router_publico.get("/{token}", response_model=PedidoPublicoOut)
async def ver(
    token: str, session: SessionDep, cfg: SettingsDep, respuesta: Response
) -> PedidoPublicoOut:
    try:
        v = await servicio.ver_por_enlace(session, token)
    except servicio.EnlaceInvalido as exc:
        raise HTTPException(404, ENLACE_INVALIDO) from exc
    respuesta.headers["Cache-Control"] = "no-store"
    p = v.pedido
    return PedidoPublicoOut(
        numero=f"{p.numero}/{p.anio}",
        proveedor=v.invitacion.proveedor_nombre,
        cierre_en=v.solicitud.cierre_en,
        abierta=v.abierta,
        condiciones=v.solicitud.condiciones,
        lugar_entrega=p.lugar_entrega,
        fecha_necesaria=p.fecha_necesaria,
        items=[
            RenglonOut(
                id=i.id,
                orden=i.orden,
                descripcion=i.descripcion,
                cantidad=i.cantidad,
                unidad=i.unidad,
            )
            for i in v.items
        ],
        presentado_en=v.presentado_en,
        cargado_por_compras=v.cargado_por_compras,
        no_cotiza=v.invitacion.no_cotiza_en is not None,
        pliegos=[PliegoPublicoOut(id=x.id, descripcion=x.descripcion) for x in v.pliegos],
        archivo_max_mb=cfg.proveedores_archivo_max_mb,
    )


@router_publico.get("/{token}/pliegos/{id_pliego}")
async def pliego(token: str, id_pliego: uuid.UUID, session: SessionDep) -> Response:
    try:
        a = await servicio.pliego_por_enlace(session, token, id_pliego)
    except servicio.EnlaceInvalido as exc:
        raise HTTPException(404, ENLACE_INVALIDO) from exc
    except ERRORES as exc:
        raise _error(exc) from exc
    return responder_archivo(a.nombre, a.tipo, a.contenido)


class PresentarIn(BaseModel):
    precios: dict[uuid.UUID, str] = Field(max_length=200)
    valido_hasta: date | None = None
    plazo_entrega: str = Field(default="", max_length=400)
    forma_pago: str = Field(default="", max_length=400)
    archivo: ArchivoIn | None = None


class RecibidoOut(BaseModel):
    mensaje: str


@router_publico.put("/{token}", response_model=RecibidoOut)
async def presentar(
    token: str, cuerpo: PresentarIn, session: SessionDep, cfg: SettingsDep
) -> RecibidoOut:
    try:
        await servicio.presentar(
            session,
            cfg,
            token,
            precios={k: v[:30] for k, v in cuerpo.precios.items()},
            condiciones=Condiciones(cuerpo.valido_hasta, cuerpo.plazo_entrega, cuerpo.forma_pago),
            archivo=cuerpo.archivo.recibido() if cuerpo.archivo else None,
        )
    except servicio.EnlaceInvalido as exc:
        raise HTTPException(404, ENLACE_INVALIDO) from exc
    except ERRORES as exc:
        raise _error(exc) from exc
    return RecibidoOut(mensaje="Recibimos tu presupuesto. Se abre cuando venza el plazo.")


@router_publico.post("/{token}/no-cotiza", response_model=RecibidoOut)
async def avisar_no_cotiza(token: str, cuerpo: NoCotizaIn, session: SessionDep) -> RecibidoOut:
    try:
        await servicio.avisar_no_cotiza(session, token, motivo=cuerpo.motivo)
    except servicio.EnlaceInvalido as exc:
        raise HTTPException(404, ENLACE_INVALIDO) from exc
    except ERRORES as exc:
        raise _error(exc) from exc
    return RecibidoOut(mensaje="Gracias por avisar. Quedó anotado que no vas a cotizar.")
