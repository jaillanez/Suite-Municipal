"""API del correo de liquidaciones: configuración del buzón, «Leer ahora» y bandeja de revisión.

Los permisos se controlan en `application/correo.py`. La contraseña solo entra (nunca sale).
"""

from __future__ import annotations

import base64
import binascii
import re
import uuid
from datetime import date, datetime
from urllib.parse import quote

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from municipal.modules.bancos.api.rutas import ERRORES, AlcanceDep, SessionDep, _error
from municipal.modules.bancos.application import correo
from municipal.modules.bancos.domain.correo import (
    ETIQUETA_ESTADO,
    INICIO_ADJUNTO,
    Estado,
    tipo_real,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido

router = APIRouter(prefix="/api/v1/bancos/correo", tags=["bancos"])

# Tipos que el navegador puede mostrar sin riesgo; el resto se baja como archivo.
TIPOS_SEGUROS = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "text/csv",
    "text/plain",
    "application/zip",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class ConfigOut(BaseModel):
    servidor: str
    puerto: int
    usuario: str
    tiene_clave: bool
    carpetas: list[str]
    frases: list[str]
    hora: str
    activo: bool
    ultima_lectura_en: datetime | None
    ultimo_resultado: str
    ultimo_ok: bool | None
    actualizado_en: datetime | None
    actualizado_por: str | None
    programada: bool
    hay_clave_servidor: bool
    administra: bool
    opera: bool


def _config(v: correo.VistaConfig) -> ConfigOut:
    return ConfigOut(
        servidor=v.servidor,
        puerto=v.puerto,
        usuario=v.usuario,
        tiene_clave=v.tiene_clave,
        carpetas=v.carpetas,
        frases=v.frases,
        hora=v.hora.strftime("%H:%M"),
        activo=v.activo,
        ultima_lectura_en=v.ultima_lectura_en,
        ultimo_resultado=v.ultimo_resultado,
        ultimo_ok=v.ultimo_ok,
        actualizado_en=v.actualizado_en,
        actualizado_por=v.actualizado_por,
        programada=v.programada,
        hay_clave_servidor=v.hay_clave_servidor,
        administra=v.administra,
        opera=v.opera,
    )


@router.get("/config", response_model=ConfigOut)
async def ver_config(alcance: AlcanceDep, session: SessionDep) -> ConfigOut:
    try:
        return _config(await correo.ver_config(session, alcance))
    except ERRORES as exc:
        raise _error(exc) from exc


class ConfigIn(BaseModel):
    servidor: str = Field(max_length=300)
    puerto: int
    usuario: str = Field(max_length=300)
    clave: str | None = Field(default=None, max_length=200)  # vacía: se mantiene la guardada
    carpetas: str = Field(default="INBOX", max_length=4000)  # una por renglón
    frases: str = Field(default="", max_length=6000)
    hora: str = Field(default="07:00", max_length=10)
    activo: bool = False


@router.put("/config", response_model=ConfigOut)
async def guardar_config(cuerpo: ConfigIn, alcance: AlcanceDep, session: SessionDep) -> ConfigOut:
    try:
        v = await correo.guardar_config(
            session,
            alcance,
            servidor=cuerpo.servidor,
            puerto=cuerpo.puerto,
            usuario=cuerpo.usuario,
            clave=cuerpo.clave,
            carpeta=cuerpo.carpetas,
            frases=cuerpo.frases,
            hora=cuerpo.hora,
            activo=cuerpo.activo,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _config(v)


class TextoOut(BaseModel):
    mensaje: str


@router.post("/probar", response_model=TextoOut)
async def probar(alcance: AlcanceDep, session: SessionDep) -> TextoOut:
    try:
        return TextoOut(mensaje=await correo.probar(session, alcance))
    except ERRORES as exc:
        raise _error(exc) from exc


class LecturaOut(BaseModel):
    revisados: int
    guardados: int
    repetidos: int
    mensaje: str


@router.post("/leer", response_model=LecturaOut)
async def leer(alcance: AlcanceDep, session: SessionDep) -> LecturaOut:
    try:
        r = await correo.leer_ahora(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    return LecturaOut(
        revisados=r.revisados, guardados=r.guardados, repetidos=r.repetidos, mensaje=r.texto
    )


class AdjuntoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    tipo: str
    tamanio: int


class MensajeOut(BaseModel):
    id: uuid.UUID
    carpeta: str
    remitente: str
    asunto: str
    recibido_en: datetime | None
    leido_en: datetime
    estado: str
    estado_etiqueta: str
    nota: str
    revisado_por: str | None
    revisado_en: datetime | None
    omitidos: list[str]
    adjuntos: list[AdjuntoOut]
    texto: str | None = None


VISTA_PREVIA = 3000  # en la lista; el texto completo, en el detalle


def _mensaje(v: correo.MensajeVista, con_texto: bool = False) -> MensajeOut:
    m = v.m
    return MensajeOut(
        id=m.id,
        carpeta=m.carpeta,
        remitente=m.remitente,
        asunto=m.asunto,
        recibido_en=m.recibido_en,
        leido_en=m.leido_en,
        estado=m.estado,
        estado_etiqueta=ETIQUETA_ESTADO[Estado(m.estado)],
        nota=m.nota,
        revisado_por=m.revisado_por,
        revisado_en=m.revisado_en,
        omitidos=[o for o in m.omitidos.splitlines() if o.strip()],
        adjuntos=[
            AdjuntoOut(id=a.id, nombre=a.nombre, tipo=a.tipo, tamanio=a.tamanio) for a in v.adjuntos
        ],
        texto=m.texto if con_texto else m.texto[:VISTA_PREVIA],
    )


class BandejaOut(BaseModel):
    mensajes: list[MensajeOut]
    pendientes: int
    opera: bool


@router.get("/mensajes", response_model=BandejaOut)
async def bandeja(
    alcance: AlcanceDep,
    session: SessionDep,
    estado: str | None = Query(default=None, max_length=20),
    desde: date | None = None,
    hasta: date | None = None,
) -> BandejaOut:
    try:
        b = await correo.bandeja(session, alcance, estado, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return BandejaOut(
        mensajes=[_mensaje(v) for v in b.mensajes], pendientes=b.pendientes, opera=b.opera
    )


@router.get("/mensajes/{id_mensaje}", response_model=MensajeOut)
async def ver_mensaje(
    id_mensaje: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> MensajeOut:
    try:
        return _mensaje(await correo.mensaje(session, alcance, id_mensaje), con_texto=True)
    except ERRORES as exc:
        raise _error(exc) from exc


class RevisarIn(BaseModel):
    estado: str = Field(max_length=20)
    nota: str | None = Field(default=None, max_length=1000)


@router.put("/mensajes/{id_mensaje}", response_model=MensajeOut)
async def revisar(
    id_mensaje: uuid.UUID, cuerpo: RevisarIn, alcance: AlcanceDep, session: SessionDep
) -> MensajeOut:
    try:
        v = await correo.revisar(
            session, alcance, id_mensaje, estado=cuerpo.estado, nota=cuerpo.nota
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _mensaje(v, con_texto=True)


class ArchivoIn(BaseModel):
    nombre: str = Field(max_length=255)
    contenido: str = Field(max_length=14 * 1024 * 1024)  # base64 de hasta 10 MB


class SubirIn(BaseModel):
    origen: str = Field(max_length=100)
    detalle: str | None = Field(default=None, max_length=1000)
    archivos: list[ArchivoIn] = Field(max_length=10)


@router.post("/mensajes", response_model=MensajeOut, status_code=201)
async def subir(cuerpo: SubirIn, alcance: AlcanceDep, session: SessionDep) -> MensajeOut:
    """Sube a la bandeja una liquidación bajada de la página del canal."""
    try:
        archivos = [
            (a.nombre, base64.b64decode(a.contenido, validate=True)) for a in cuerpo.archivos
        ]
    except (binascii.Error, ValueError) as exc:
        raise _error(BancoInvalido("No se pudo leer el archivo: probá subirlo de nuevo.")) from exc
    try:
        v = await correo.subir(
            session, alcance, origen=cuerpo.origen, detalle=cuerpo.detalle, archivos=archivos
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _mensaje(v, con_texto=True)


TIPOS_A_LA_VISTA = {"application/pdf", "image/png", "image/jpeg"}


@router.get("/mensajes/{id_mensaje}/adjuntos/{id_adjunto}")
async def bajar_adjunto(
    id_mensaje: uuid.UUID,
    id_adjunto: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    ver: bool = False,
) -> Response:
    """El archivo para bajar, o para verlo dentro de la pantalla (`?ver=true`, solo PDF e
    imágenes)."""
    try:
        a = await correo.adjunto(session, alcance, id_mensaje, id_adjunto)
    except ERRORES as exc:
        raise _error(exc) from exc
    tipo = tipo_real(a.tipo, a.contenido[:INICIO_ADJUNTO])
    if tipo not in TIPOS_SEGUROS:
        tipo = "application/octet-stream"
    simple = re.sub(r"[^A-Za-z0-9._-]", "_", a.nombre) or "adjunto"
    return Response(
        content=a.contenido,
        media_type=tipo,
        headers={
            "Content-Disposition": (
                f"{'inline' if ver and tipo in TIPOS_A_LA_VISTA else 'attachment'}; "
                f"filename=\"{simple}\"; filename*=UTF-8''{quote(a.nombre)}"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )
