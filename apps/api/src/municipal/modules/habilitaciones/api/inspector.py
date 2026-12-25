"""Lo que usa el inspector desde el celular, la verificación pública de su credencial y los
pedidos de inspección que manda Riva+."""

from __future__ import annotations

import io
import uuid
from datetime import datetime
from typing import Annotated, Any

import segno
from fastapi import APIRouter, Depends, Header, Response
from pydantic import AwareDatetime, BaseModel, Field

from municipal.modules.habilitaciones.api.comercio import (
    ParadaOut,
    RutaOut,
    imagen,
    parada_out,
    ruta_out,
)
from municipal.modules.habilitaciones.api.rutas import (
    MAX_BASE64,
    SessionDep,
    SettingsDep,
    _bytes,
    _hacer,
)
from municipal.modules.habilitaciones.application import derivaciones, inspector
from municipal.modules.habilitaciones.domain.relevamiento import FirmaEstado, Respuesta, TipoFoto
from municipal.modules.habilitaciones.domain.ruta import ResultadoParada
from municipal.modules.habilitaciones.infrastructure.models import DerivacionModel
from municipal.modules.identidad.api.deps import ActorDep

router = APIRouter(prefix="/api/v1/inspector", tags=["inspector"])
router_publico = APIRouter(prefix="/api/v1/publico/inspectores", tags=["inspector"])


class YoOut(BaseModel):
    es_inspector: bool
    id: uuid.UUID | None
    nombre: str


@router.get("/yo", response_model=YoOut)
async def yo(actor: ActorDep, session: SessionDep) -> YoOut:
    i = await inspector.yo(session, actor)
    return YoOut(es_inspector=i is not None, id=i.id if i else None, nombre=i.nombre if i else "")


class VersionOut(BaseModel):
    version: str


class PaqueteOut(VersionOut):
    datos: dict[str, Any]


@router.get("/paquete/version", response_model=VersionOut)
async def version_paquete(actor: ActorDep, session: SessionDep) -> VersionOut:
    return VersionOut(version=(await _hacer(inspector.paquete(session, actor))).version)


@router.get("/paquete", response_model=PaqueteOut)
async def bajar_paquete(actor: ActorDep, session: SessionDep) -> PaqueteOut:
    p = await _hacer(inspector.paquete(session, actor))
    return PaqueteOut(version=p.version, datos=p.datos)


@router.get("/ruta", response_model=RutaOut | None)
async def mi_ruta(actor: ActorDep, session: SessionDep) -> RutaOut | None:
    r = await _hacer(inspector.mi_ruta(session, actor))
    return ruta_out(r) if r else None


@router.post("/ruta/iniciar", response_model=RutaOut)
async def iniciar(actor: ActorDep, session: SessionDep) -> RutaOut:
    return ruta_out(await _hacer(inspector.iniciar(session, actor)))


class MarcarIn(BaseModel):
    resultado: ResultadoParada
    conforme: bool | None = None
    observaciones: str = Field(default="", max_length=4000)
    visita: str = Field(default="", max_length=80)
    marcada_en: AwareDatetime | None = None


@router.put("/paradas/{id_parada}", response_model=ParadaOut)
async def marcar(
    id_parada: uuid.UUID, cuerpo: MarcarIn, actor: ActorDep, session: SessionDep
) -> ParadaOut:
    return parada_out(
        await _hacer(
            inspector.marcar(
                session,
                actor,
                id_parada,
                resultado=cuerpo.resultado,
                conforme=cuerpo.conforme,
                observaciones=cuerpo.observaciones,
                clave_visita=cuerpo.visita,
                marcada_en=cuerpo.marcada_en,
            )
        )
    )


Corto = Annotated[str, Field(max_length=300)]


class IdentidadIn(BaseModel):
    """Los mismos datos que toma la ficha de la app actual."""

    razon_social: Corto = ""
    nombre_fantasia: Corto = ""
    titular: Corto = ""
    dni_propietario: Corto = ""


class DomicilioIn(BaseModel):
    calle: Corto = ""
    numero: Corto = ""
    cardinal: Corto = ""
    nomenclatura_catastral: Corto = ""


class ControlIn(BaseModel):
    item_id: uuid.UUID
    respuesta: Respuesta
    nota: str = Field(default="", max_length=1000)


class FirmaIn(BaseModel):
    estado: FirmaEstado
    texto: str = Field(default="", max_length=10_000)
    version: str = Field(default="", max_length=40)
    nombre: str = Field(default="", max_length=200)
    dni: str = Field(default="", max_length=20)
    motivo: str = Field(default="", max_length=1000)
    firmado_en: AwareDatetime | None = None


class VisitaIn(BaseModel):
    clave: str = Field(max_length=80)
    padron_id: uuid.UUID | None = None
    fecha: AwareDatetime
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    identidad: IdentidadIn = Field(default_factory=IdentidadIn)
    domicilio: DomicilioIn = Field(default_factory=DomicilioIn)
    control: list[ControlIn] = Field(default_factory=list, max_length=100)
    firma: FirmaIn


class VisitaRecibidaOut(BaseModel):
    id: uuid.UUID


@router.post("/visitas", response_model=VisitaRecibidaOut)
async def registrar_visita(
    cuerpo: VisitaIn, actor: ActorDep, session: SessionDep
) -> VisitaRecibidaOut:
    v = await _hacer(
        inspector.registrar_visita(
            session,
            actor,
            inspector.DatosVisita(
                clave=cuerpo.clave,
                padron_id=cuerpo.padron_id,
                fecha=cuerpo.fecha,
                lat=cuerpo.lat,
                lon=cuerpo.lon,
                identidad=cuerpo.identidad.model_dump(),
                domicilio=cuerpo.domicilio.model_dump(),
                control=[
                    inspector.RespuestaControl(c.item_id, c.respuesta, c.nota)
                    for c in cuerpo.control
                ],
                firma=inspector.Firma(**cuerpo.firma.model_dump()),
            ),
        )
    )
    return VisitaRecibidaOut(id=v.id)


class FotoIn(BaseModel):
    contenido_base64: str = Field(max_length=MAX_BASE64)


@router.put("/visitas/{clave}/fotos/{tipo}", status_code=204)
async def subir_foto(
    clave: str, tipo: TipoFoto, cuerpo: FotoIn, actor: ActorDep, session: SessionDep
) -> None:
    contenido = _bytes(cuerpo.contenido_base64)
    await _hacer(inspector.agregar_foto(session, actor, clave, tipo, contenido))


# --- Credencial ----------------------------------------------------------------------------------


class CredencialOut(BaseModel):
    nombre: str
    vence_en: datetime
    direccion: str  # lo que abre el QR
    qr: str
    tiene_foto: bool


def _qr(texto: str) -> str:
    salida = io.BytesIO()
    segno.make(texto, error="m").save(salida, kind="svg", scale=6, border=2, xmldecl=False)
    return salida.getvalue().decode()


@router.get("/credencial", response_model=CredencialOut)
async def credencial(actor: ActorDep, session: SessionDep, cfg: SettingsDep) -> CredencialOut:
    i = await _hacer(inspector.credencial(session, actor))
    assert i.credencial_vence_en is not None
    direccion = f"{cfg.web_url.rstrip('/')}/verificar-inspector/{i.credencial_codigo}"
    return CredencialOut(
        nombre=i.nombre,
        vence_en=i.credencial_vence_en,
        direccion=direccion,
        qr=_qr(direccion),
        tiene_foto=bool(i.foto_tipo),
    )


@router.put("/credencial/foto", status_code=204)
async def foto_credencial(cuerpo: FotoIn, actor: ActorDep, session: SessionDep) -> None:
    contenido = _bytes(cuerpo.contenido_base64)
    await _hacer(inspector.guardar_foto_credencial(session, actor, contenido))


class CredencialPublicaOut(BaseModel):
    nombre: str
    funcion: str
    vence_en: datetime
    tiene_foto: bool


@router_publico.get("/{codigo}", response_model=CredencialPublicaOut)
async def verificar(codigo: str, session: SessionDep) -> CredencialPublicaOut:
    i = await _hacer(inspector.verificar_credencial(session, codigo))
    assert i.credencial_vence_en is not None
    return CredencialPublicaOut(
        nombre=i.nombre,
        funcion="Inspector municipal",
        vence_en=i.credencial_vence_en,
        tiene_foto=bool(i.foto_tipo),
    )


@router_publico.get("/{codigo}/foto")
async def foto_publica(codigo: str, session: SessionDep) -> Response:
    i = await _hacer(inspector.verificar_credencial(session, codigo))
    if not i.foto:
        return Response(status_code=404)
    return imagen(i.foto, i.foto_tipo)


# --- Pedidos de inspección de Riva+ --------------------------------------------------------------


async def _clave(
    cfg: SettingsDep, clave: Annotated[str, Header(alias="X-Clave-Integracion")] = ""
) -> None:
    async def exigir() -> None:
        derivaciones.exigir_clave(cfg, clave)

    await _hacer(exigir())


router_integracion = APIRouter(
    prefix="/api/v1/integraciones/derivaciones",
    tags=["integraciones"],
    dependencies=[Depends(_clave)],
)


class DerivacionIn(BaseModel):
    """Lo que hace falta para ir a mirar. Sin datos de quien reclamó."""

    model_config = {"extra": "forbid"}

    codigo: str = Field(max_length=40)
    detalle: str = Field(max_length=4000)
    referencia: str = Field(default="", max_length=200)
    domicilio: str = Field(max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)


class DerivacionOut(BaseModel):
    codigo: str
    estado: str
    inspeccionada_en: datetime | None


def _derivacion(d: DerivacionModel) -> DerivacionOut:
    return DerivacionOut(codigo=d.codigo, estado=d.estado, inspeccionada_en=d.inspeccionada_en)


@router_integracion.put("/{externo_id}", response_model=DerivacionOut)
async def recibir(
    externo_id: uuid.UUID, cuerpo: DerivacionIn, session: SessionDep
) -> DerivacionOut:
    return _derivacion(
        await _hacer(
            derivaciones.recibir(session, externo_id=str(externo_id), **cuerpo.model_dump())
        )
    )


@router_integracion.get("/{externo_id}", response_model=DerivacionOut)
async def consultar(externo_id: uuid.UUID, session: SessionDep) -> DerivacionOut:
    return _derivacion(await _hacer(derivaciones.consultar(session, str(externo_id))))


@router_integracion.delete("/{externo_id}", response_model=DerivacionOut)
async def anular(externo_id: uuid.UUID, session: SessionDep) -> DerivacionOut:
    return _derivacion(await _hacer(derivaciones.anular(session, str(externo_id))))
