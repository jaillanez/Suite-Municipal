"""Rutas del registro de proveedores: portal público (sin cuenta) y revisión interna."""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.identidad.api.deps import requiere
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.modules.proveedores.application import inscripcion as servicio
from municipal.modules.proveedores.domain.cuit import formatear_cuit, tipo_persona
from municipal.modules.proveedores.domain.inscripcion import (
    EDITABLE_POR_PROVEEDOR,
    ETIQUETAS_ESTADO,
    ETIQUETAS_IVA,
    REQUIEREN_MOTIVO,
    CondicionIva,
    DatosInvalidos,
    DatosProveedor,
    EstadoInscripcion,
    TransicionInvalida,
    pasos_posibles,
    validar_datos,
)
from municipal.modules.proveedores.infrastructure.models import ProveedorModel
from municipal.shared.infrastructure.correo import Correo, get_correo
from municipal.shared.infrastructure.database import get_session

router_publico = APIRouter(prefix="/api/v1/publico/proveedores", tags=["proveedores (público)"])
router = APIRouter(prefix="/api/v1/proveedores", tags=["proveedores"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
CorreoDep = Annotated[Correo, Depends(get_correo)]
RevisorDep = Annotated[Actor, Depends(requiere(Permiso.REVISAR_PROVEEDORES))]

ENLACE_INVALIDO = (
    "El enlace no es válido o venció. Si ya te inscribiste, volvé a presentar el formulario con tu "
    "CUIT y te mandamos un enlace nuevo al correo registrado."
)
RECIBIDA = (
    "Recibimos la solicitud. Te enviamos un correo con el enlace para seguir el trámite. "
    "Si no lo ves, revisá la carpeta de correo no deseado."
)
MAX_ARCHIVOS = 30
# Base64 agranda el archivo un tercio; el tamaño real se controla después de decodificar.
MAX_BASE64 = 64 * 1024 * 1024


# --- Esquemas --------------------------------------------------------------------------------


class OpcionOut(BaseModel):
    valor: str
    etiqueta: str


class DocumentoPedidoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    descripcion: str
    obligatorio: bool
    exige_vencimiento: bool


class RubroOut(BaseModel):
    id: uuid.UUID
    nombre: str


class RequisitosOut(BaseModel):
    documentos: list[DocumentoPedidoOut]
    rubros: list[RubroOut]
    condiciones_iva: list[OpcionOut]
    archivo_max_mb: int
    tipos_archivo: list[str]


class ArchivoIn(BaseModel):
    documento_id: uuid.UUID
    nombre_archivo: str = Field(max_length=300)
    contenido_base64: str = Field(max_length=MAX_BASE64)
    vencimiento: date | None = None


class InscripcionIn(BaseModel):
    cuit: str = Field(max_length=20)
    razon_social: str = Field(max_length=300)
    nombre_fantasia: str = Field(default="", max_length=300)
    domicilio_fiscal: str = Field(max_length=300)
    localidad: str = Field(max_length=200)
    provincia: str = Field(max_length=100)
    codigo_postal: str = Field(max_length=20)
    telefono: str = Field(max_length=50)
    email: str = Field(max_length=300)
    condicion_iva: str = Field(max_length=40)
    ingresos_brutos: str = Field(max_length=60)
    rubros: list[uuid.UUID] = Field(max_length=100)
    archivos: list[ArchivoIn] = Field(default_factory=list, max_length=MAX_ARCHIVOS)


class RecibidaOut(BaseModel):
    mensaje: str


class ArchivoOut(BaseModel):
    id: uuid.UUID
    documento_id: uuid.UUID
    documento: str
    nombre_archivo: str
    tipo: str
    tamano: int
    vencimiento: date | None
    subido_en: datetime


class DatosOut(BaseModel):
    cuit: str
    cuit_formateado: str
    tipo_persona: str
    razon_social: str
    nombre_fantasia: str
    domicilio_fiscal: str
    localidad: str
    provincia: str
    codigo_postal: str
    telefono: str
    email: str
    condicion_iva: str
    condicion_iva_etiqueta: str
    ingresos_brutos: str


class SeguimientoOut(BaseModel):
    estado: EstadoInscripcion
    estado_etiqueta: str
    motivo: str
    puede_corregir: bool
    presentada_en: datetime
    actualizado_en: datetime
    datos: DatosOut
    rubros: list[RubroOut]
    archivos: list[ArchivoOut]


class ProveedorResumenOut(BaseModel):
    id: uuid.UUID
    cuit_formateado: str
    razon_social: str
    nombre_fantasia: str
    estado: EstadoInscripcion
    estado_etiqueta: str
    presentada_en: datetime
    actualizado_en: datetime


class ListadoOut(BaseModel):
    proveedores: list[ProveedorResumenOut]
    totales: dict[str, int]


class PasoOut(BaseModel):
    estado: EstadoInscripcion
    etiqueta: str
    requiere_motivo: bool


class ProveedorDetalleOut(SeguimientoOut):
    id: uuid.UUID
    pasos: list[PasoOut]


class CambioEstadoIn(BaseModel):
    estado: EstadoInscripcion
    motivo: str = Field(default="", max_length=2000)


class HabilitadoOut(BaseModel):
    habilitado: bool


# --- Ayudas ----------------------------------------------------------------------------------


def _error(exc: DatosInvalidos) -> HTTPException:
    return HTTPException(422, detail=str(exc))


def _datos(cuerpo: InscripcionIn) -> DatosProveedor:
    try:
        return validar_datos(
            cuit=cuerpo.cuit,
            razon_social=cuerpo.razon_social,
            nombre_fantasia=cuerpo.nombre_fantasia,
            domicilio_fiscal=cuerpo.domicilio_fiscal,
            localidad=cuerpo.localidad,
            provincia=cuerpo.provincia,
            codigo_postal=cuerpo.codigo_postal,
            telefono=cuerpo.telefono,
            email=cuerpo.email,
            condicion_iva=cuerpo.condicion_iva,
            ingresos_brutos=cuerpo.ingresos_brutos,
        )
    except DatosInvalidos as exc:
        raise _error(exc) from exc


def _adjuntos(cuerpo: InscripcionIn) -> list[servicio.AdjuntoRecibido]:
    resultado = []
    for a in cuerpo.archivos:
        try:
            contenido = base64.b64decode(a.contenido_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(
                422, "Uno de los archivos llegó dañado. Volvé a adjuntarlo."
            ) from exc
        resultado.append(
            servicio.AdjuntoRecibido(a.documento_id, a.nombre_archivo, contenido, a.vencimiento)
        )
    return resultado


async def _enviar(correo: Correo, resultado: servicio.Resultado) -> None:
    for m in resultado.mensajes:
        await run_in_threadpool(correo.enviar, m)


def _datos_out(f: ProveedorModel) -> DatosOut:
    return DatosOut(
        cuit=f.cuit,
        cuit_formateado=formatear_cuit(f.cuit),
        tipo_persona=tipo_persona(f.cuit).value,
        razon_social=f.razon_social,
        nombre_fantasia=f.nombre_fantasia,
        domicilio_fiscal=f.domicilio_fiscal,
        localidad=f.localidad,
        provincia=f.provincia,
        codigo_postal=f.codigo_postal,
        telefono=f.telefono,
        email=f.email,
        condicion_iva=f.condicion_iva,
        condicion_iva_etiqueta=ETIQUETAS_IVA[CondicionIva(f.condicion_iva)],
        ingresos_brutos=f.ingresos_brutos,
    )


async def _seguimiento(session: AsyncSession, f: ProveedorModel) -> dict[str, object]:
    estado = EstadoInscripcion(f.estado)
    nombres = await servicio.nombres_documentos(session)
    return {
        "estado": estado,
        "estado_etiqueta": ETIQUETAS_ESTADO[estado],
        "motivo": f.motivo_estado,
        "puede_corregir": estado in EDITABLE_POR_PROVEEDOR,
        "presentada_en": f.presentada_en,
        "actualizado_en": f.actualizado_en,
        "datos": _datos_out(f),
        "rubros": [
            RubroOut(id=r.id, nombre=r.nombre) for r in await servicio.rubros_de(session, f.id)
        ],
        "archivos": [
            ArchivoOut(
                id=a.id,
                documento_id=a.documento_id,
                documento=nombres.get(a.documento_id, ""),
                nombre_archivo=a.nombre_archivo,
                tipo=a.tipo,
                tamano=a.tamano,
                vencimiento=a.vencimiento,
                subido_en=a.subido_en,
            )
            for a in await servicio.archivos_vigentes(session, f.id)
        ],
    }


# --- Portal público --------------------------------------------------------------------------


@router_publico.get("/requisitos", response_model=RequisitosOut)
async def requisitos(session: SessionDep, cfg: SettingsDep) -> RequisitosOut:
    docs, rubros = await servicio.requisitos(session)
    return RequisitosOut(
        documentos=[
            DocumentoPedidoOut(
                id=d.id,
                nombre=d.nombre,
                descripcion=d.descripcion,
                obligatorio=d.obligatorio,
                exige_vencimiento=d.exige_vencimiento,
            )
            for d in docs
        ],
        rubros=[RubroOut(id=r.id, nombre=r.nombre) for r in rubros],
        condiciones_iva=[OpcionOut(valor=c.value, etiqueta=e) for c, e in ETIQUETAS_IVA.items()],
        archivo_max_mb=cfg.proveedores_archivo_max_mb,
        tipos_archivo=["PDF", "JPG", "PNG"],
    )


@router_publico.post("/inscripcion", response_model=RecibidaOut, status_code=202)
async def presentar(
    cuerpo: InscripcionIn, session: SessionDep, cfg: SettingsDep, correo: CorreoDep
) -> RecibidaOut:
    datos = _datos(cuerpo)
    try:
        resultado = await servicio.presentar(session, cfg, datos, cuerpo.rubros, _adjuntos(cuerpo))
    except DatosInvalidos as exc:
        raise _error(exc) from exc
    await _enviar(correo, resultado)
    return RecibidaOut(mensaje=RECIBIDA)


@router_publico.get("/seguimiento/{token}", response_model=SeguimientoOut)
async def seguimiento(token: str, session: SessionDep) -> SeguimientoOut:
    try:
        fila = await servicio.por_enlace(session, token)
    except servicio.EnlaceInvalido as exc:
        raise HTTPException(404, ENLACE_INVALIDO) from exc
    return SeguimientoOut.model_validate(await _seguimiento(session, fila))


@router_publico.put("/seguimiento/{token}", response_model=RecibidaOut)
async def corregir(
    token: str, cuerpo: InscripcionIn, session: SessionDep, cfg: SettingsDep, correo: CorreoDep
) -> RecibidaOut:
    datos = _datos(cuerpo)
    try:
        resultado = await servicio.corregir(
            session, cfg, token, datos, cuerpo.rubros, _adjuntos(cuerpo)
        )
    except servicio.EnlaceInvalido as exc:
        raise HTTPException(404, ENLACE_INVALIDO) from exc
    except servicio.NoEditable as exc:
        raise HTTPException(409, str(exc)) from exc
    except DatosInvalidos as exc:
        raise _error(exc) from exc
    await _enviar(correo, resultado)
    return RecibidaOut(
        mensaje="Recibimos la corrección. Te enviamos un correo con el enlace nuevo del trámite."
    )


# --- Revisión interna ------------------------------------------------------------------------


@router.get("", response_model=ListadoOut)
async def listar(
    _: RevisorDep,
    session: SessionDep,
    estado: EstadoInscripcion | None = None,
    q: Annotated[str, Query(max_length=100)] = "",
) -> ListadoOut:
    filas = await servicio.listar(session, estado, q)
    return ListadoOut(
        proveedores=[
            ProveedorResumenOut(
                id=f.id,
                cuit_formateado=formatear_cuit(f.cuit),
                razon_social=f.razon_social,
                nombre_fantasia=f.nombre_fantasia,
                estado=EstadoInscripcion(f.estado),
                estado_etiqueta=ETIQUETAS_ESTADO[EstadoInscripcion(f.estado)],
                presentada_en=f.presentada_en,
                actualizado_en=f.actualizado_en,
            )
            for f in filas
        ],
        totales=await servicio.contar_por_estado(session),
    )


@router.get("/habilitado/{cuit}", response_model=HabilitadoOut)
async def habilitado(cuit: str, _: RevisorDep, session: SessionDep) -> HabilitadoOut:
    limpio = "".join(c for c in cuit if c.isdigit())
    return HabilitadoOut(habilitado=await servicio.esta_habilitado(session, limpio))


@router.get("/{proveedor_id}", response_model=ProveedorDetalleOut)
async def detalle(
    proveedor_id: uuid.UUID, _: RevisorDep, session: SessionDep
) -> ProveedorDetalleOut:
    try:
        fila = await servicio.obtener(session, proveedor_id)
    except servicio.ProveedorInexistente as exc:
        raise HTTPException(404, "El proveedor no existe.") from exc
    estado = EstadoInscripcion(fila.estado)
    pasos = [
        PasoOut(estado=p, etiqueta=ETIQUETAS_ESTADO[p], requiere_motivo=p in REQUIEREN_MOTIVO)
        for p in EstadoInscripcion
        if p in pasos_posibles(estado)
    ]
    return ProveedorDetalleOut.model_validate(
        {**(await _seguimiento(session, fila)), "id": fila.id, "pasos": pasos}
    )


@router.get("/{proveedor_id}/archivos/{archivo_id}")
async def descargar(
    proveedor_id: uuid.UUID, archivo_id: uuid.UUID, _: RevisorDep, session: SessionDep
) -> Response:
    try:
        fila = await servicio.archivo(session, proveedor_id, archivo_id)
    except servicio.ProveedorInexistente as exc:
        raise HTTPException(404, "El archivo no existe.") from exc
    # Solo ASCII en el encabezado; el nombre completo se ve en la pantalla.
    nombre = fila.nombre_archivo.encode("ascii", "ignore").decode().replace('"', "") or "archivo"
    return Response(
        content=fila.contenido,
        media_type=fila.tipo,
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/{proveedor_id}/estado", response_model=ProveedorDetalleOut)
async def cambiar_estado(
    proveedor_id: uuid.UUID,
    cuerpo: CambioEstadoIn,
    actor: RevisorDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> ProveedorDetalleOut:
    try:
        resultado = await servicio.cambiar_estado(
            session, cfg, actor, proveedor_id, cuerpo.estado, cuerpo.motivo
        )
    except servicio.ProveedorInexistente as exc:
        raise HTTPException(404, "El proveedor no existe.") from exc
    except TransicionInvalida as exc:
        raise HTTPException(409, str(exc)) from exc
    except DatosInvalidos as exc:
        raise _error(exc) from exc
    await _enviar(correo, resultado)
    return await detalle(proveedor_id, actor, session)
