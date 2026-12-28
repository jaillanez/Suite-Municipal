"""Lo que pide el sitio comercio.rivadavia.gob.ar, con el mismo contrato que ya usa.

Las pantallas del sitio no cambian: solo pasan a leer y guardar en 1908. Por eso las rutas, los
campos y los códigos (SOL-XXXX-XXXX) son los de suite-tarjeta. La web de 1908 publica estas rutas
(la API no está expuesta) y pasa los errores a ``detail``; el proxy del dominio decide cuándo
usarlas. Todo es público y muestra lo mínimo: nada de titular, DNI ni CUIT.
"""

from __future__ import annotations

import uuid
from collections import defaultdict, deque
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.habilitaciones.api.rutas import MAX_BASE64, CorreoDep, _bytes
from municipal.modules.habilitaciones.application import servicio, sitio
from municipal.modules.habilitaciones.application.servicio import (
    ArchivoRecibido,
    CodigoVencido,
    EnlaceInvalido,
)
from municipal.modules.habilitaciones.domain.reglas import (
    ETIQUETA_SOLICITUD,
    DatosSolicitud,
    EstadoSolicitud,
    HabilitacionInvalida,
)
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/sitio-comercio", tags=["sitio de Comercio"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

# El proxy usa esta diferencia: con 404, el código puede ser todavía de Riva+; con 410, no.
SIN_TRAMITE = "No encontramos una solicitud con ese código."
CODIGO_VENCIDO = "Ese código de seguimiento venció. Consultá en la oficina de Comercio."
HORA = 3600.0
# Los mismos topes por hora y por dirección que tenía el sitio.
TOPES = {"crear": 5, "documento": 40, "consulta": 60, "buscar": 120, "verificar": 120}
_usos: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def _tope(que: str, request: Request) -> None:
    """Freno contra programas automáticos. En memoria: la API corre con un solo proceso."""
    reenviado = request.headers.get("x-forwarded-for", "")
    # El último salto lo agrega el proxy propio; los anteriores los puede inventar cualquiera.
    ip = reenviado.split(",")[-1].strip() or (request.client.host if request.client else "?")
    ahora = monotonic()
    if len(_usos) > 10_000:
        for clave in [c for c, u in _usos.items() if not u or u[-1] < ahora - HORA]:
            del _usos[clave]
    usos = _usos[(que, ip)]
    while usos and usos[0] < ahora - HORA:
        usos.popleft()
    if len(usos) >= TOPES[que]:
        raise HTTPException(429, "Recibimos muchos pedidos desde acá. Probá más tarde.")
    usos.append(ahora)


class DocumentoOut(BaseModel):
    id: str
    nombre: str
    descripcion: str
    obligatorio: bool
    orden: int
    activo: bool = True


@router.get("/solicitudes/documentos", response_model=list[DocumentoOut])
async def documentos(session: SessionDep) -> list[DocumentoOut]:
    return [
        DocumentoOut(
            id=str(d.id),
            nombre=d.nombre,
            descripcion=d.descripcion,
            obligatorio=d.obligatorio,
            orden=n,
        )
        for n, d in enumerate(await servicio.documentos(session, solo_activos=True), start=1)
    ]


class SugerenciaOut(BaseModel):
    id: str
    nombre: str
    domicilio: str
    rubro: str
    id_padron: str | None


@router.get("/solicitudes/sugerencias", response_model=list[SugerenciaOut])
async def sugerencias(session: SessionDep, request: Request, q: str) -> list[SugerenciaOut]:
    _tope("buscar", request)
    return [
        SugerenciaOut(
            id=str(s.id),
            nombre=s.nombre,
            domicilio=s.domicilio,
            rubro=s.rubro,
            id_padron=str(s.id) if s.inscripto else None,
        )
        for s in await sitio.sugerencias(session, q[:120])
    ]


class CalleOut(BaseModel):
    nombre: str
    cardinal: str


@router.get("/solicitudes/calles", response_model=list[CalleOut])
async def calles(session: SessionDep, request: Request, q: str) -> list[CalleOut]:
    _tope("buscar", request)
    return [
        CalleOut(nombre=c.nombre, cardinal=c.cardinal or "SIN")
        for c in await sitio.calles(session, q[:120])
    ]


class SolicitudIn(BaseModel):
    propietario_nombre: str = Field(default="", max_length=200)
    propietario_apellido: str = Field(default="", max_length=200)
    dni: str = Field(default="", max_length=20)
    nombre_fantasia: str = Field(default="", max_length=300)
    razon_social: str = Field(default="", max_length=300)
    calle: str = Field(default="", max_length=300)
    cardinal: str = Field(default="SIN", max_length=20)
    numero: str = Field(default="", max_length=40)
    nomenclatura_catastral: str = Field(default="", max_length=40)
    rubro: str = Field(default="", max_length=200)
    telefono: str = Field(min_length=10, max_length=20)
    email: str = Field(min_length=3, max_length=255)
    id_comercio: str | None = Field(default=None, max_length=64)
    apodo: str = Field(default="", max_length=200)  # campo trampa


class SolicitudCreadaOut(BaseModel):
    codigo: str
    id: str
    codigo_enviado_email: bool


@router.post("/solicitudes", response_model=SolicitudCreadaOut, status_code=201)
async def crear(
    datos: SolicitudIn, session: SessionDep, cfg: SettingsDep, correo: CorreoDep, request: Request
) -> SolicitudCreadaOut:
    if datos.apodo.strip():  # no se guarda nada y no se le avisa
        return SolicitudCreadaOut(
            codigo=sitio.nuevo_codigo(), id=str(uuid.uuid4()), codigo_enviado_email=False
        )
    _tope("crear", request)
    try:
        s, codigo, mensaje = await sitio.presentar(
            session,
            cfg,
            DatosSolicitud(
                titular_nombre=datos.propietario_nombre,
                titular_apellido=datos.propietario_apellido,
                dni=datos.dni,
                razon_social=datos.razon_social,
                nombre_fantasia=datos.nombre_fantasia,
                calle=sitio.calle_con_cardinal(datos.calle, datos.cardinal),
                numero=datos.numero,
                nomenclatura_catastral=datos.nomenclatura_catastral,
                rubro=datos.rubro,
                telefono=datos.telefono,
                email=datos.email,
            ),
            datos.id_comercio,
        )
    except HabilitacionInvalida as exc:
        raise HTTPException(422, str(exc)) from exc
    enviado = await run_in_threadpool(correo.enviar, mensaje)
    return SolicitudCreadaOut(codigo=codigo, id=str(s.id), codigo_enviado_email=enviado)


class PapelIn(BaseModel):
    """El sitio lo manda como formulario; la web de 1908 lo pasa así, como los demás papeles."""

    tipo: str = Field(max_length=200)
    nombre_archivo: str = Field(max_length=300)
    contenido_base64: str = Field(max_length=MAX_BASE64)


class ArchivoOut(BaseModel):
    nombre_archivo: str


@router.post("/solicitudes/{codigo}/documento", response_model=ArchivoOut)
async def adjuntar(
    codigo: str, papel: PapelIn, session: SessionDep, cfg: SettingsDep, request: Request
) -> ArchivoOut:
    _tope("documento", request)
    contenido = _bytes(papel.contenido_base64)
    try:
        doc = await sitio.documento_por_nombre(session, papel.tipo)
        nombre = await sitio.adjuntar(
            session, cfg, codigo, ArchivoRecibido(doc.id, papel.nombre_archivo, contenido)
        )
    except CodigoVencido as exc:
        raise HTTPException(410, CODIGO_VENCIDO) from exc
    except EnlaceInvalido as exc:
        raise HTTPException(404, SIN_TRAMITE) from exc
    except HabilitacionInvalida as exc:
        raise HTTPException(422, str(exc)) from exc
    return ArchivoOut(nombre_archivo=nombre)


class SeguimientoOut(BaseModel):
    codigo: str
    estado: str
    falta: str
    creado_en: str
    nombre: str
    domicilio: str
    documentos: list[str]


@router.get("/solicitudes/seguimiento/{codigo}", response_model=SeguimientoOut)
async def seguimiento(codigo: str, session: SessionDep, request: Request) -> SeguimientoOut:
    _tope("consulta", request)
    limpio = sitio.normalizar_codigo(codigo)
    try:
        s = await servicio.por_enlace(session, limpio)
    except CodigoVencido as exc:
        raise HTTPException(410, CODIGO_VENCIDO) from exc
    except EnlaceInvalido as exc:
        raise HTTPException(404, SIN_TRAMITE) from exc
    estado = EstadoSolicitud(s.estado)
    return SeguimientoOut(
        codigo=limpio,
        estado=ETIQUETA_SOLICITUD[estado],
        falta=s.motivo if estado is EstadoSolicitud.FALTA_DOCUMENTACION else "",
        creado_en=s.presentada_en.isoformat(),
        nombre=s.nombre_fantasia or s.razon_social,
        domicilio=f"{s.calle} {s.numero_puerta}".strip(),
        documentos=[a.nombre_archivo for a in await servicio.archivos_vigentes(session, s.id)],
    )


class VerificacionOut(BaseModel):
    nombre: str
    domicilio: str
    rubro: str
    tipo: str
    estado: str
    vigente: bool
    vence_el: str | None


@router.get("/habilitaciones/verificar/{codigo}", response_model=VerificacionOut)
async def verificar(codigo: str, session: SessionDep, request: Request) -> VerificacionOut:
    _tope("verificar", request)
    try:
        v = await servicio.verificar(session, codigo)
    except (servicio.NoExiste, HabilitacionInvalida) as exc:
        raise HTTPException(404, "No encontramos esa habilitación.") from exc
    h = v.habilitacion
    return VerificacionOut(
        nombre=h.nombre,
        domicilio=h.domicilio,
        rubro=h.rubro,
        tipo="definitiva" if h.definitiva_en else "provisoria",
        estado=str(v.estado).lower(),
        vigente=v.vigente,
        vence_el=h.vence_el.isoformat() if h.vence_el else None,
    )
