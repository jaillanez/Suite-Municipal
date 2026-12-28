"""Rutas de Habilitaciones: formulario público y seguimiento (sin cuenta), verificación pública
del certificado, y la bandeja interna de Comercio."""

from __future__ import annotations

import base64
import binascii
import io
import uuid
from collections.abc import Awaitable
from datetime import date, datetime
from typing import Annotated

import segno
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.habilitaciones.application import (
    cuenta,
    inspector,
    padron,
    servicio,
    unificar,
)
from municipal.modules.habilitaciones.application.servicio import (
    ArchivoRecibido,
    EnlaceInvalido,
    NoExiste,
    Repetido,
    Resultado,
    SinPermiso,
)
from municipal.modules.habilitaciones.domain.reglas import (
    CAMPOS_PLANTILLA,
    ETIQUETA_ALERTA,
    ETIQUETA_HABILITACION,
    ETIQUETA_SOLICITUD,
    REQUIEREN_MOTIVO,
    DatosSolicitud,
    EstadoSolicitud,
    HabilitacionInvalida,
    Parametros,
    pasos_solicitud,
)
from municipal.modules.habilitaciones.domain.ruta import ETIQUETA_RESULTADO, ResultadoParada
from municipal.modules.habilitaciones.infrastructure.models import (
    DecretoModel,
    HabilitacionModel,
    SolicitudModel,
)
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.infrastructure.correo import Correo, get_correo
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/habilitaciones", tags=["habilitaciones"])
router_publico = APIRouter(prefix="/api/v1/publico/habilitaciones", tags=["habilitaciones"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
CorreoDep = Annotated[Correo, Depends(get_correo)]
# Base64 agranda un tercio; el tamaño real de cada archivo se controla al decodificar.
MAX_BASE64 = 12_000_000

ENLACE_INVALIDO = (
    "El enlace no es válido o venció. Si necesitás uno nuevo, comunicate con la Dirección de "
    "Comercio del municipio."
)
RECIBIDA = (
    "Recibimos la solicitud. Te enviamos un correo con el número y el enlace para seguir el "
    "trámite. Si no lo ves, revisá la carpeta de correo no deseado."
)


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]


async def _hacer[T](coro: Awaitable[T]) -> T:
    try:
        return await coro
    except (NoExiste, EnlaceInvalido) as exc:
        raise HTTPException(404, str(exc) or ENLACE_INVALIDO) from exc
    except SinPermiso as exc:
        raise HTTPException(403, str(exc)) from exc
    except Repetido as exc:
        raise HTTPException(409, str(exc)) from exc
    except HabilitacionInvalida as exc:
        raise HTTPException(422, str(exc)) from exc


async def _enviar[T](correo: Correo, r: Resultado[T]) -> T:
    for m in r.mensajes:
        await run_in_threadpool(correo.enviar, m)
    return r.valor


def _bytes(b64: str) -> bytes:
    try:
        return base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "Un archivo llegó dañado. Probá de nuevo.") from exc


# --- Esquemas compartidos ----------------------------------------------------------------------


class ArchivoIn(BaseModel):
    documento_id: uuid.UUID
    nombre_archivo: str = Field(max_length=300)
    contenido_base64: str = Field(max_length=MAX_BASE64)


def _archivos(lista: list[ArchivoIn]) -> list[ArchivoRecibido]:
    return [
        ArchivoRecibido(a.documento_id, a.nombre_archivo, _bytes(a.contenido_base64)) for a in lista
    ]


class SolicitudIn(BaseModel):
    titular_nombre: str = Field(max_length=200)
    titular_apellido: str = Field(max_length=200)
    dni: str = Field(max_length=20)
    razon_social: str = Field(max_length=300)
    nombre_fantasia: str = Field(default="", max_length=300)
    calle: str = Field(max_length=300)
    numero: str = Field(max_length=40)
    nomenclatura_catastral: str = Field(max_length=40)
    rubro: str = Field(max_length=200)
    telefono: str = Field(max_length=60)
    email: str = Field(max_length=300)
    archivos: list[ArchivoIn] = Field(default_factory=list, max_length=servicio.MAX_ARCHIVOS)
    # Campo trampa: las personas no lo ven; si viene lleno, es un programa automático.
    apodo: str = Field(default="", max_length=200)


def _datos(c: SolicitudIn) -> DatosSolicitud:
    return DatosSolicitud(
        titular_nombre=c.titular_nombre,
        titular_apellido=c.titular_apellido,
        dni=c.dni,
        razon_social=c.razon_social,
        nombre_fantasia=c.nombre_fantasia,
        calle=c.calle,
        numero=c.numero,
        nomenclatura_catastral=c.nomenclatura_catastral,
        rubro=c.rubro,
        telefono=c.telefono,
        email=c.email,
    )


class DocumentoPedidoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    descripcion: str
    obligatorio: bool


class RubroPublicoOut(BaseModel):
    nombre: str
    requisitos: list[str]


class RequisitosOut(BaseModel):
    calles: list[str]
    rubros: list[RubroPublicoOut]
    documentos: list[DocumentoPedidoOut]
    archivo_max_mb: int


class MensajeOut(BaseModel):
    mensaje: str


class ArchivoOut(BaseModel):
    id: uuid.UUID
    documento: str
    nombre_archivo: str
    tipo: str
    tamano: int
    subido_en: datetime
    subido_por: str
    solicitud: str = ""  # si viene de una repetida unificada, su número


# --- Público -----------------------------------------------------------------------------------


@router_publico.get("/requisitos", response_model=RequisitosOut)
async def requisitos(session: SessionDep, cfg: SettingsDep) -> RequisitosOut:
    return RequisitosOut(
        calles=[
            servicio.etiqueta_calle(c) for c in await servicio.calles(session, solo_activas=True)
        ],
        rubros=[
            RubroPublicoOut(nombre=r.rubro.nombre, requisitos=[q.texto for q in r.requisitos])
            for r in await servicio.rubros_para_elegir(session)
        ],
        documentos=[
            DocumentoPedidoOut(
                id=d.id, nombre=d.nombre, descripcion=d.descripcion, obligatorio=d.obligatorio
            )
            for d in await servicio.documentos(session, solo_activos=True)
        ],
        archivo_max_mb=cfg.habilitaciones_archivo_max_mb,
    )


@router_publico.post("/solicitud", response_model=MensajeOut, status_code=202)
async def presentar(
    cuerpo: SolicitudIn, session: SessionDep, cfg: SettingsDep, correo: CorreoDep
) -> MensajeOut:
    if cuerpo.apodo.strip():  # no se guarda nada y no se le avisa
        return MensajeOut(mensaje=RECIBIDA)
    await _enviar(
        correo,
        await _hacer(servicio.presentar(session, cfg, _datos(cuerpo), _archivos(cuerpo.archivos))),
    )
    return MensajeOut(mensaje=RECIBIDA)


class HabilitacionResumenPublicoOut(BaseModel):
    codigo: str
    estado: str
    estado_etiqueta: str
    vence_el: date | None


class SeguimientoOut(BaseModel):
    numero: str
    estado: str
    estado_etiqueta: str
    motivo: str
    puede_completar: bool
    nombre: str
    domicilio: str
    rubro: str
    presentada_en: datetime
    actualizado_en: datetime
    archivos: list[str]  # papel y nombre del archivo; nada interno
    documentos: list[DocumentoPedidoOut]
    archivo_max_mb: int
    habilitacion: HabilitacionResumenPublicoOut | None


@router_publico.get("/seguimiento/{token}", response_model=SeguimientoOut)
async def seguimiento(token: str, session: SessionDep, cfg: SettingsDep) -> SeguimientoOut:
    return await armar_seguimiento(session, cfg, await _hacer(servicio.por_enlace(session, token)))


async def armar_seguimiento(
    session: AsyncSession, cfg: Settings, s: SolicitudModel
) -> SeguimientoOut:
    """Lo que ve el titular de su solicitud; nada interno."""
    hab = await servicio.habilitacion_de_solicitud(session, s)
    estado = EstadoSolicitud(s.estado)
    return SeguimientoOut(
        numero=servicio.numero_solicitud(s),
        estado=estado.value,
        estado_etiqueta=ETIQUETA_SOLICITUD[estado],
        motivo=s.motivo,
        puede_completar=estado is EstadoSolicitud.FALTA_DOCUMENTACION,
        nombre=s.nombre_fantasia or s.razon_social,
        domicilio=f"{s.calle} {s.numero_puerta}".strip(),
        rubro=s.rubro,
        presentada_en=s.presentada_en,
        actualizado_en=s.actualizado_en,
        archivos=[
            f"{a.nombre_documento}: {a.nombre_archivo}"
            for a in await servicio.archivos_vigentes(session, s.id)
        ],
        documentos=[
            DocumentoPedidoOut(
                id=d.id, nombre=d.nombre, descripcion=d.descripcion, obligatorio=d.obligatorio
            )
            for d in await servicio.documentos(session, solo_activos=True)
        ],
        archivo_max_mb=cfg.habilitaciones_archivo_max_mb,
        habilitacion=(
            HabilitacionResumenPublicoOut(
                codigo=hab[0].codigo,
                estado=hab[1],
                estado_etiqueta=ETIQUETA_HABILITACION.get(hab[1], hab[1]),
                vence_el=hab[0].vence_el,
            )
            if hab
            else None
        ),
    )


class CompletarIn(BaseModel):
    archivos: list[ArchivoIn] = Field(max_length=servicio.MAX_ARCHIVOS)


@router_publico.post("/seguimiento/{token}/archivos", response_model=MensajeOut)
async def completar(
    token: str, cuerpo: CompletarIn, session: SessionDep, cfg: SettingsDep
) -> MensajeOut:
    await _hacer(servicio.completar(session, cfg, token, _archivos(cuerpo.archivos)))
    return MensajeOut(mensaje="Recibimos los papeles. La solicitud volvió a revisión.")


class VerificacionOut(BaseModel):
    codigo: str
    nombre: str
    domicilio: str
    rubro: str
    tipo: str  # Provisoria | Definitiva
    estado: str
    estado_etiqueta: str
    vigente: bool
    vence_el: date | None


@router_publico.get("/verificar/{codigo}", response_model=VerificacionOut)
async def verificar(codigo: str, session: SessionDep) -> VerificacionOut:
    """Lo mínimo: nombre, domicilio, rubro y vigencia. Nada del titular ni de su documento."""
    v = await _hacer(servicio.verificar(session, codigo))
    h = v.habilitacion
    return VerificacionOut(
        codigo=h.codigo,
        nombre=h.nombre,
        domicilio=h.domicilio,
        rubro=h.rubro,
        tipo="Definitiva" if h.definitiva_en else "Provisoria",
        estado=v.estado,
        estado_etiqueta=ETIQUETA_HABILITACION.get(v.estado, v.estado),
        vigente=v.vigente,
        vence_el=h.vence_el,
    )


# --- Acceso y configuración --------------------------------------------------------------------


class AccesoOut(BaseModel):
    ve: bool
    opera: bool
    configura: bool
    hoy: date


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await _hacer(servicio.acceso(session, alcance))
    return AccesoOut(ve=a.ve, opera=a.opera, configura=a.configura, hoy=servicio.hoy())


class ParametrosIO(BaseModel):
    provisoria_dias: int
    permite_prorroga: bool
    prorroga_dias: int
    max_prorrogas: int
    al_vencer_caduca: bool
    inspeccion_obligatoria: bool
    dias_subsanar: int
    definitiva_vence: bool
    definitiva_vigencia_dias: int
    aviso_previo_dias: int


class ConfigOut(BaseModel):
    oficina_comercio: str
    oficinas_consulta: list[str]
    oficinas: dict[str, str]  # código → nombre, para elegir
    parametros: ParametrosIO
    plantilla_decreto: str
    plantilla_version: int
    campos_plantilla: list[str]
    firmante: str
    actualizado_en: datetime
    actualizado_por: str


class ConfigIn(BaseModel):
    oficina_comercio: str = Field(default="", max_length=12)
    oficinas_consulta: list[str] = Field(default_factory=list, max_length=50)
    parametros: ParametrosIO
    plantilla_decreto: str = Field(max_length=10_000)
    firmante: str = Field(default="", max_length=200)


async def _config_out(session: AsyncSession) -> ConfigOut:
    cfg = await servicio.configuracion(session)
    p = servicio.parametros(cfg)
    return ConfigOut(
        oficina_comercio=cfg.oficina_comercio,
        oficinas_consulta=list(cfg.oficinas_consulta),
        oficinas={
            o.codigo: o.nombre
            for o in await expedientes.listar_oficinas(session)
            if o.activa or o.codigo == cfg.oficina_comercio or o.codigo in cfg.oficinas_consulta
        },
        parametros=ParametrosIO(**{k: getattr(p, k) for k in Parametros.__dataclass_fields__}),
        plantilla_decreto=cfg.plantilla_decreto,
        plantilla_version=cfg.plantilla_version,
        campos_plantilla=list(CAMPOS_PLANTILLA),
        firmante=cfg.firmante,
        actualizado_en=cfg.actualizado_en,
        actualizado_por=cfg.actualizado_por,
    )


@router.get("/configuracion", response_model=ConfigOut)
async def ver_configuracion(alcance: AlcanceDep, session: SessionDep) -> ConfigOut:
    await _hacer(servicio.exigir_ve(session, alcance))
    return await _config_out(session)


@router.put("/configuracion", response_model=ConfigOut)
async def guardar_configuracion(
    cuerpo: ConfigIn, alcance: AlcanceDep, session: SessionDep
) -> ConfigOut:
    await _hacer(
        servicio.actualizar_configuracion(
            session,
            alcance,
            oficina_comercio=cuerpo.oficina_comercio,
            oficinas_consulta=cuerpo.oficinas_consulta,
            params=Parametros(**cuerpo.parametros.model_dump()),
            plantilla_decreto=cuerpo.plantilla_decreto,
            firmante=cuerpo.firmante,
        )
    )
    return await _config_out(session)


class CalleOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activa: bool


@router.get("/calles", response_model=list[CalleOut])
async def lista_calles(alcance: AlcanceDep, session: SessionDep) -> list[CalleOut]:
    await _hacer(servicio.exigir_ve(session, alcance))
    return [
        CalleOut(id=c.id, nombre=c.nombre, activa=c.activa) for c in await servicio.calles(session)
    ]


class ImportarCallesIn(BaseModel):
    texto: str = Field(max_length=500_000)


class ImportarCallesOut(BaseModel):
    agregadas: int
    repetidas: int


@router.post("/calles/importar", response_model=ImportarCallesOut)
async def importar_calles(
    cuerpo: ImportarCallesIn, alcance: AlcanceDep, session: SessionDep
) -> ImportarCallesOut:
    agregadas, repetidas = await _hacer(servicio.importar_calles(session, alcance, cuerpo.texto))
    return ImportarCallesOut(agregadas=agregadas, repetidas=repetidas)


class RequisitoOut(BaseModel):
    id: uuid.UUID
    texto: str
    activo: bool


class RubroOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activo: bool
    requisitos: list[RequisitoOut]


class RubroIn(BaseModel):
    nombre: str = Field(max_length=200)
    activo: bool = True


class RequisitoIn(BaseModel):
    texto: str = Field(max_length=400)
    activo: bool = True


@router.get("/rubros", response_model=list[RubroOut])
async def lista_rubros(alcance: AlcanceDep, session: SessionDep) -> list[RubroOut]:
    await _hacer(servicio.exigir_ve(session, alcance))
    return [
        RubroOut(
            id=r.rubro.id,
            nombre=r.rubro.nombre,
            activo=r.rubro.activo,
            requisitos=[
                RequisitoOut(id=q.id, texto=q.texto, activo=q.activo) for q in r.requisitos
            ],
        )
        for r in await servicio.rubros(session)
    ]


@router.post("/rubros", status_code=201)
async def crear_rubro(cuerpo: RubroIn, alcance: AlcanceDep, session: SessionDep) -> dict[str, str]:
    r = await _hacer(servicio.guardar_rubro(session, alcance, None, cuerpo.nombre, cuerpo.activo))
    return {"id": str(r.id)}


@router.put("/rubros/{id_rubro}")
async def editar_rubro(
    id_rubro: uuid.UUID, cuerpo: RubroIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    r = await _hacer(
        servicio.guardar_rubro(session, alcance, id_rubro, cuerpo.nombre, cuerpo.activo)
    )
    return {"id": str(r.id)}


@router.post("/rubros/{id_rubro}/requisitos", status_code=201)
async def crear_requisito(
    id_rubro: uuid.UUID, cuerpo: RequisitoIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    q = await _hacer(
        servicio.guardar_requisito(
            session, alcance, None, rubro_id=id_rubro, texto=cuerpo.texto, activo=cuerpo.activo
        )
    )
    return {"id": str(q.id)}


@router.put("/rubros/{id_rubro}/requisitos/{id_requisito}")
async def editar_requisito(
    id_rubro: uuid.UUID,
    id_requisito: uuid.UUID,
    cuerpo: RequisitoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> dict[str, str]:
    q = await _hacer(
        servicio.guardar_requisito(
            session,
            alcance,
            id_requisito,
            rubro_id=id_rubro,
            texto=cuerpo.texto,
            activo=cuerpo.activo,
        )
    )
    return {"id": str(q.id)}


class DocumentoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    descripcion: str
    obligatorio: bool
    activo: bool
    orden: int


class DocumentoIn(BaseModel):
    nombre: str = Field(max_length=300)
    descripcion: str = Field(default="", max_length=400)
    obligatorio: bool = False
    activo: bool = True
    orden: int = 0


@router.get("/documentos", response_model=list[DocumentoOut])
async def lista_documentos(alcance: AlcanceDep, session: SessionDep) -> list[DocumentoOut]:
    await _hacer(servicio.exigir_ve(session, alcance))
    return [
        DocumentoOut(
            id=d.id,
            nombre=d.nombre,
            descripcion=d.descripcion,
            obligatorio=d.obligatorio,
            activo=d.activo,
            orden=d.orden,
        )
        for d in await servicio.documentos(session)
    ]


async def _guardar_doc(
    id_doc: uuid.UUID | None, cuerpo: DocumentoIn, alcance: Alcance, session: AsyncSession
) -> dict[str, str]:
    d = await _hacer(
        servicio.guardar_documento(
            session,
            alcance,
            id_doc,
            nombre=cuerpo.nombre,
            descripcion=cuerpo.descripcion,
            obligatorio=cuerpo.obligatorio,
            activo=cuerpo.activo,
            orden=cuerpo.orden,
        )
    )
    return {"id": str(d.id)}


@router.post("/documentos", status_code=201)
async def crear_documento(
    cuerpo: DocumentoIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    return await _guardar_doc(None, cuerpo, alcance, session)


@router.put("/documentos/{id_documento}")
async def editar_documento(
    id_documento: uuid.UUID, cuerpo: DocumentoIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    return await _guardar_doc(id_documento, cuerpo, alcance, session)


# --- Solicitudes -------------------------------------------------------------------------------


class OpcionOut(BaseModel):
    valor: str
    etiqueta: str


class SolicitudFilaOut(BaseModel):
    id: uuid.UUID
    numero: str
    estado: str
    estado_etiqueta: str
    origen: str
    nombre: str
    titular: str
    domicilio: str
    rubro: str
    tomada_por: str
    presentada_en: datetime
    unificada: bool  # repetida que ya se unió a otra
    posible_repetida: bool
    correo_por_revisar: bool  # con otro DNI: Mi cuenta no la muestra


def _fila(
    s: SolicitudModel, posible_repetida: bool = False, correo_por_revisar: bool = False
) -> SolicitudFilaOut:
    return SolicitudFilaOut(
        id=s.id,
        numero=servicio.numero_solicitud(s),
        estado=s.estado,
        estado_etiqueta=servicio.etiqueta_solicitud(s.estado),
        origen=s.origen,
        nombre=s.nombre_fantasia or s.razon_social,
        titular=f"{s.titular_apellido}, {s.titular_nombre}",
        domicilio=f"{s.calle} {s.numero_puerta}".strip(),
        rubro=s.rubro,
        tomada_por=s.tomada_por,
        presentada_en=s.presentada_en,
        unificada=s.unificada_en_id is not None,
        posible_repetida=posible_repetida,
        correo_por_revisar=correo_por_revisar,
    )


class BuscarSolicitudesIn(BaseModel):
    estado: EstadoSolicitud | None = None
    q: str = Field(default="", max_length=100)
    mias: bool = False


@router.post("/solicitudes/buscar", response_model=list[SolicitudFilaOut])
async def lista_solicitudes(
    cuerpo: BuscarSolicitudesIn, alcance: AlcanceDep, session: SessionDep
) -> list[SolicitudFilaOut]:
    """Es un POST para que un nombre o un DNI no quede en la dirección ni en los registros."""
    filas = await _hacer(
        servicio.listar_solicitudes(
            session, alcance, estado=cuerpo.estado, q=cuerpo.q, mias=cuerpo.mias
        )
    )
    repetidas = await servicio.posibles_repetidas(session, filas)
    correos = await cuenta.por_revisar(session, filas)
    return [_fila(s, s.id in repetidas, s.id in correos) for s in filas]


@router.post("/solicitudes", response_model=SolicitudFilaOut, status_code=201)
async def cargar_solicitud(
    cuerpo: SolicitudIn,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> SolicitudFilaOut:
    s = await _enviar(
        correo,
        await _hacer(
            servicio.cargar_manual(
                session, cfg, alcance, _datos(cuerpo), _archivos(cuerpo.archivos)
            )
        ),
    )
    return _fila(s)


class HistorialOut(BaseModel):
    fecha: datetime
    estado_anterior: str
    estado_nuevo: str
    detalle: str
    por: str
    solicitud: str = ""  # si viene de una repetida unificada, su número


class ComercioVinculadoOut(BaseModel):
    """El comercio del padrón al que corresponde el trámite."""

    id: uuid.UUID
    nombre: str
    inscripcion: str
    domicilio: str


async def _vinculado(
    session: AsyncSession, id_padron: uuid.UUID | None
) -> ComercioVinculadoOut | None:
    c = await padron.comercio_vinculado(session, id_padron)
    return (
        ComercioVinculadoOut(
            id=c.id,
            nombre=padron.nombre_de(c),
            inscripcion=c.inscripcion,
            domicilio=padron.domicilio_de(c),
        )
        if c
        else None
    )


class SolicitudDetalleOut(BaseModel):
    fila: SolicitudFilaOut
    titular_nombre: str
    titular_apellido: str
    dni: str
    razon_social: str
    nombre_fantasia: str
    calle: str
    numero_puerta: str
    nomenclatura_catastral: str
    telefono: str
    email: str
    motivo: str
    pasos: list[OpcionOut]
    requieren_motivo: list[str]
    archivos: list[ArchivoOut]
    historial: list[HistorialOut]
    requisitos_rubro: list[str]
    habilitacion_id: uuid.UUID | None
    comercio: ComercioVinculadoOut | None
    unificada_en: SolicitudFilaOut | None
    unificadas: list[SolicitudFilaOut]
    repetidas: list[SolicitudFilaOut]  # se le pueden unificar
    correo_compartido: bool  # el mismo correo figura con otro DNI
    correo_revisado: bool  # y Comercio dejó que se vea en Mi cuenta


@router.get("/solicitudes/{id_solicitud}", response_model=SolicitudDetalleOut)
async def ver_solicitud(
    id_solicitud: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> SolicitudDetalleOut:
    f = await _hacer(servicio.ficha_solicitud(session, alcance, id_solicitud))
    s = f.solicitud
    unificadas = await unificar.unificadas_en(session, s.id)
    numero_de = {u.id: servicio.numero_solicitud(u) for u in unificadas}
    queda = await session.get(SolicitudModel, s.unificada_en_id) if s.unificada_en_id else None
    return SolicitudDetalleOut(
        fila=_fila(s),
        titular_nombre=s.titular_nombre,
        titular_apellido=s.titular_apellido,
        dni=s.dni,
        razon_social=s.razon_social,
        nombre_fantasia=s.nombre_fantasia,
        calle=s.calle,
        numero_puerta=s.numero_puerta,
        nomenclatura_catastral=s.nomenclatura_catastral,
        telefono=s.telefono,
        email=s.email,
        motivo=s.motivo,
        pasos=[
            OpcionOut(valor=p.value, etiqueta=ETIQUETA_SOLICITUD[p])
            for p in pasos_solicitud(EstadoSolicitud(s.estado))
            if queda is None
        ],
        requieren_motivo=[e.value for e in REQUIEREN_MOTIVO],
        archivos=[
            ArchivoOut(
                id=a.id,
                documento=a.nombre_documento,
                nombre_archivo=a.nombre_archivo,
                tipo=a.tipo,
                tamano=a.tamano,
                subido_en=a.subido_en,
                subido_por=a.subido_por,
                solicitud=numero_de.get(a.solicitud_id, ""),
            )
            for a in f.archivos
        ],
        historial=[
            HistorialOut(
                fecha=h.fecha,
                estado_anterior=h.estado_anterior,
                estado_nuevo=h.estado_nuevo,
                detalle=h.detalle,
                por=h.por,
                solicitud=numero_de.get(h.solicitud_id, ""),
            )
            for h in f.historial
        ],
        requisitos_rubro=f.requisitos_rubro,
        habilitacion_id=f.habilitacion.id if f.habilitacion else None,
        comercio=await _vinculado(session, s.padron_id),
        unificada_en=_fila(queda) if queda else None,
        unificadas=[_fila(u) for u in unificadas],
        repetidas=[_fila(r) for r in await unificar.repetidas_de(session, s)],
        correo_compartido=await cuenta.correo_compartido(session, s.id),
        correo_revisado=s.correo_revisado,
    )


@router.get("/archivos/{id_archivo}")
async def bajar_archivo(
    id_archivo: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    a = await _hacer(servicio.archivo(session, alcance, id_archivo))
    return Response(
        a.contenido,
        media_type=a.tipo,
        headers={
            "Content-Disposition": f'inline; filename="{a.nombre_archivo}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/solicitudes/{id_solicitud}/tomar", response_model=SolicitudFilaOut)
async def tomar(
    id_solicitud: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> SolicitudFilaOut:
    return _fila(await _hacer(servicio.tomar(session, alcance, id_solicitud)))


class UnificarIn(BaseModel):
    repetidas: list[uuid.UUID] = Field(min_length=1, max_length=20)


@router.post("/solicitudes/{id_solicitud}/unificar", response_model=SolicitudFilaOut)
async def unificar_repetidas(
    id_solicitud: uuid.UUID, cuerpo: UnificarIn, alcance: AlcanceDep, session: SessionDep
) -> SolicitudFilaOut:
    s = await _hacer(unificar.unificar(session, alcance, id_solicitud, cuerpo.repetidas))
    await session.commit()
    return _fila(s)


@router.post("/solicitudes/{id_solicitud}/separar", response_model=SolicitudFilaOut)
async def separar(
    id_solicitud: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> SolicitudFilaOut:
    s = await _hacer(unificar.separar(session, alcance, id_solicitud))
    await session.commit()
    return _fila(s)


class RevisarCorreoIn(BaseModel):
    mostrar: bool


@router.post("/solicitudes/{id_solicitud}/correo", response_model=SolicitudFilaOut)
async def revisar_correo(
    id_solicitud: uuid.UUID, cuerpo: RevisarCorreoIn, alcance: AlcanceDep, session: SessionDep
) -> SolicitudFilaOut:
    s = await _hacer(cuenta.revisar_correo(session, alcance, id_solicitud, cuerpo.mostrar))
    await session.commit()
    return _fila(s)


class CambioEstadoIn(BaseModel):
    estado: EstadoSolicitud
    motivo: str = Field(default="", max_length=4000)


@router.post("/solicitudes/{id_solicitud}/estado", response_model=SolicitudFilaOut)
async def cambiar_estado(
    id_solicitud: uuid.UUID,
    cuerpo: CambioEstadoIn,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> SolicitudFilaOut:
    s = await _enviar(
        correo,
        await _hacer(
            servicio.cambiar_estado_solicitud(
                session, cfg, alcance, id_solicitud, cuerpo.estado, cuerpo.motivo
            )
        ),
    )
    return _fila(s)


# --- Habilitaciones ----------------------------------------------------------------------------


class HabilitacionFilaOut(BaseModel):
    id: uuid.UUID
    codigo: str
    estado: str
    estado_etiqueta: str
    nombre: str
    rubro: str
    domicilio: str
    vence_el: date | None
    subsanar_hasta: date | None
    alerta: str | None
    alerta_etiqueta: str | None


def _hab_fila(h: HabilitacionModel, estado: str, aviso: object) -> HabilitacionFilaOut:
    from municipal.modules.habilitaciones.domain.reglas import Alerta

    a = aviso if isinstance(aviso, Alerta) else None
    return HabilitacionFilaOut(
        id=h.id,
        codigo=h.codigo,
        estado=estado,
        estado_etiqueta=ETIQUETA_HABILITACION.get(estado, estado),
        nombre=h.nombre,
        rubro=h.rubro,
        domicilio=h.domicilio,
        vence_el=h.vence_el,
        subsanar_hasta=h.subsanar_hasta,
        alerta=a.value if a else None,
        alerta_etiqueta=ETIQUETA_ALERTA[a] if a else None,
    )


@router.get("", response_model=list[HabilitacionFilaOut])
async def lista(
    alcance: AlcanceDep,
    session: SessionDep,
    estado: Annotated[
        str,
        Query(pattern="^(|PROVISORIA|CON_OBSERVACIONES|DEFINITIVA|VENCIDA|CADUCADA|SIN_EFECTO)$"),
    ] = "",
    q: Annotated[str, Query(max_length=100)] = "",
    todas: bool = False,
) -> list[HabilitacionFilaOut]:
    filas = await _hacer(
        servicio.listar(session, alcance, estado=estado, q=q, solo_pendientes=not todas)
    )
    return [_hab_fila(f.habilitacion, f.estado, f.alerta) for f in filas]


class InspeccionHechaOut(BaseModel):
    id: uuid.UUID
    habilitacion_id: uuid.UUID
    nombre: str
    domicilio: str
    fecha: date
    inspector: str
    conforme: bool
    observaciones: str
    tiene_acta: bool


class InspeccionesOut(BaseModel):
    esperan: list[HabilitacionFilaOut]
    hechas: list[InspeccionHechaOut]


@router.get("/inspecciones", response_model=InspeccionesOut)
async def listar_inspecciones(alcance: AlcanceDep, session: SessionDep) -> InspeccionesOut:
    esperan, hechas = await _hacer(servicio.inspecciones(session, alcance))
    return InspeccionesOut(
        esperan=[_hab_fila(f.habilitacion, f.estado, f.alerta) for f in esperan],
        hechas=[
            InspeccionHechaOut(
                id=i.id,
                habilitacion_id=h.id,
                nombre=h.nombre,
                domicilio=h.domicilio,
                fecha=i.fecha,
                inspector=i.inspector,
                conforme=i.conforme,
                observaciones=i.observaciones,
                tiene_acta=bool(i.acta_nombre),
            )
            for i, h in hechas
        ],
    )


@router.post("/solicitudes/{id_solicitud}/provisoria", response_model=HabilitacionFilaOut)
async def emitir_provisoria(
    id_solicitud: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> HabilitacionFilaOut:
    h = await _enviar(
        correo, await _hacer(servicio.emitir_provisoria(session, cfg, alcance, id_solicitud))
    )
    f = await servicio.fila_actual(session, h)
    return _hab_fila(h, f.estado, f.alerta)


class InspeccionOut(BaseModel):
    id: uuid.UUID
    fecha: date
    inspector: str
    conforme: bool
    observaciones: str
    acta_nombre: str
    registrada_por: str
    registrada_en: datetime


class DecretoOut(BaseModel):
    id: uuid.UUID
    tipo: str
    numero: str
    fecha: date
    firmante: str
    sin_efecto: bool
    deja_sin_efecto: str | None
    registrado_por: str
    registrado_en: datetime


class VisitaDeRutaOut(BaseModel):
    ruta_id: uuid.UUID
    fecha: date
    inspector: str
    resultado: str | None
    resultado_etiqueta: str
    conforme: bool | None
    observaciones: str
    relevamiento_id: uuid.UUID | None


class FichaOut(BaseModel):
    fila: HabilitacionFilaOut
    vigente: bool
    provisoria_en: date
    definitiva_en: date | None
    prorrogas_usadas: int
    observaciones: str
    inspeccion_conforme: bool
    solicitud_id: uuid.UUID
    solicitud_numero: str
    titular: str
    telefono: str
    email: str
    inspecciones: list[InspeccionOut]
    decretos: list[DecretoOut]
    historial: list[HistorialOut]
    requisitos_rubro: list[str]
    prorroga: str | None  # None: se puede prorrogar; si no, por qué no
    definitiva: str | None
    parametros: ParametrosIO
    firmante_sugerido: str
    comercio: ComercioVinculadoOut | None
    inspeccion_pedida_en: datetime | None
    visitas: list[VisitaDeRutaOut]


def _numero(d: DecretoModel) -> str:
    return f"{d.numero}/{d.anio}"


@router.get("/{id_habilitacion}", response_model=FichaOut)
async def ficha(id_habilitacion: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> FichaOut:
    f = await _hacer(servicio.ficha(session, alcance, id_habilitacion))
    h, s = f.habilitacion, f.solicitud
    por_id = {d.id: d for d in f.decretos}
    cfg = await servicio.configuracion(session)
    return FichaOut(
        fila=_hab_fila(h, f.estado, f.alerta),
        vigente=f.vigente,
        provisoria_en=h.provisoria_en,
        definitiva_en=h.definitiva_en,
        prorrogas_usadas=h.prorrogas_usadas,
        observaciones=h.observaciones,
        inspeccion_conforme=h.inspeccion_conforme,
        solicitud_id=s.id,
        solicitud_numero=servicio.numero_solicitud(s),
        titular=f"{s.titular_nombre} {s.titular_apellido}",
        telefono=s.telefono,
        email=s.email,
        inspecciones=[
            InspeccionOut(
                id=i.id,
                fecha=i.fecha,
                inspector=i.inspector,
                conforme=i.conforme,
                observaciones=i.observaciones,
                acta_nombre=i.acta_nombre,
                registrada_por=i.registrada_por,
                registrada_en=i.registrada_en,
            )
            for i in f.inspecciones
        ],
        decretos=[
            DecretoOut(
                id=d.id,
                tipo=d.tipo,
                numero=_numero(d),
                fecha=d.fecha,
                firmante=d.firmante,
                sin_efecto=d.id in f.anulados,
                deja_sin_efecto=(
                    _numero(por_id[d.deja_sin_efecto_id])
                    if d.deja_sin_efecto_id in por_id
                    else None
                ),
                registrado_por=d.registrado_por,
                registrado_en=d.registrado_en,
            )
            for d in f.decretos
        ],
        historial=[
            HistorialOut(
                fecha=x.fecha,
                estado_anterior=x.estado_anterior,
                estado_nuevo=x.estado_nuevo,
                detalle=x.detalle,
                por=x.por,
            )
            for x in f.historial
        ],
        requisitos_rubro=f.requisitos_rubro,
        prorroga=f.prorroga,
        definitiva=f.definitiva,
        parametros=ParametrosIO(
            **{k: getattr(f.parametros, k) for k in Parametros.__dataclass_fields__}
        ),
        firmante_sugerido=cfg.firmante,
        comercio=await _vinculado(session, h.padron_id),
        inspeccion_pedida_en=h.inspeccion_pedida_en,
        visitas=[
            VisitaDeRutaOut(
                ruta_id=r.id,
                fecha=r.fecha,
                inspector=nombre,
                resultado=p.resultado,
                resultado_etiqueta=(
                    ETIQUETA_RESULTADO[ResultadoParada(p.resultado)] if p.resultado else "Pendiente"
                ),
                conforme=p.conforme,
                observaciones=p.observaciones,
                relevamiento_id=p.relevamiento_id,
            )
            for p, r, nombre in await inspector.visitas_de_habilitacion(session, h.id)
        ],
    )


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)


@router.post("/{id_habilitacion}/prorroga", response_model=HabilitacionFilaOut)
async def prorrogar(
    id_habilitacion: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> HabilitacionFilaOut:
    h = await _hacer(servicio.prorrogar(session, alcance, id_habilitacion, cuerpo.motivo))
    f = await servicio.fila_actual(session, h)
    return _hab_fila(h, f.estado, f.alerta)


class InspeccionIn(BaseModel):
    fecha: date
    inspector: str = Field(max_length=200)
    conforme: bool
    observaciones: str = Field(default="", max_length=4000)
    acta_nombre: str = Field(default="", max_length=300)
    acta_base64: str | None = Field(default=None, max_length=MAX_BASE64)


@router.post("/{id_habilitacion}/inspecciones", response_model=HabilitacionFilaOut)
async def registrar_inspeccion(
    id_habilitacion: uuid.UUID,
    cuerpo: InspeccionIn,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
) -> HabilitacionFilaOut:
    h = await _hacer(
        servicio.registrar_inspeccion(
            session,
            alcance,
            id_habilitacion,
            fecha=cuerpo.fecha,
            inspector=cuerpo.inspector,
            conforme=cuerpo.conforme,
            observaciones=cuerpo.observaciones,
            acta_nombre=cuerpo.acta_nombre,
            acta=_bytes(cuerpo.acta_base64) if cuerpo.acta_base64 else None,
            maximo_bytes=cfg.habilitaciones_archivo_max_mb * 1024 * 1024,
        )
    )
    f = await servicio.fila_actual(session, h)
    return _hab_fila(h, f.estado, f.alerta)


@router.get("/inspecciones/{id_inspeccion}/acta")
async def bajar_acta(
    id_inspeccion: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    i = await _hacer(servicio.acta(session, alcance, id_inspeccion))
    return Response(
        i.acta or b"",
        media_type=i.acta_tipo,
        headers={
            "Content-Disposition": f'inline; filename="{i.acta_nombre}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{id_habilitacion}/definitiva", response_model=HabilitacionFilaOut)
async def otorgar_definitiva(
    id_habilitacion: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> HabilitacionFilaOut:
    h = await _enviar(
        correo, await _hacer(servicio.otorgar_definitiva(session, cfg, alcance, id_habilitacion))
    )
    f = await servicio.fila_actual(session, h)
    return _hab_fila(h, f.estado, f.alerta)


class DecretoIn(BaseModel):
    numero: int
    fecha: date
    firmante: str = Field(max_length=200)
    deja_sin_efecto_id: uuid.UUID | None = None


@router.post("/{id_habilitacion}/decretos", status_code=201)
async def registrar_decreto(
    id_habilitacion: uuid.UUID, cuerpo: DecretoIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    d = await _hacer(
        servicio.registrar_decreto(
            session,
            alcance,
            id_habilitacion,
            numero=cuerpo.numero,
            fecha=cuerpo.fecha,
            firmante=cuerpo.firmante,
            deja_sin_efecto_id=cuerpo.deja_sin_efecto_id,
        )
    )
    return {"id": str(d.id), "numero": _numero(d)}


class BajaIn(BaseModel):
    motivo: str = Field(max_length=2000)
    numero: int
    fecha: date
    firmante: str = Field(max_length=200)


@router.post("/{id_habilitacion}/baja", status_code=201)
async def dar_de_baja(
    id_habilitacion: uuid.UUID,
    cuerpo: BajaIn,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> dict[str, str]:
    d = await _enviar(
        correo,
        await _hacer(
            servicio.dar_de_baja(
                session,
                cfg,
                alcance,
                id_habilitacion,
                motivo=cuerpo.motivo,
                numero=cuerpo.numero,
                fecha=cuerpo.fecha,
                firmante=cuerpo.firmante,
            )
        ),
    )
    return {"id": str(d.id), "numero": _numero(d)}


class DecretoImprimibleOut(BaseModel):
    numero: str
    tipo: str
    fecha: date
    texto: str
    nombre: str


@router.get("/decretos/{id_decreto}", response_model=DecretoImprimibleOut)
async def ver_decreto(
    id_decreto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> DecretoImprimibleOut:
    d, h = await _hacer(servicio.decreto(session, alcance, id_decreto))
    return DecretoImprimibleOut(
        numero=_numero(d), tipo=d.tipo, fecha=d.fecha, texto=d.texto, nombre=h.nombre
    )


class CertificadoOut(BaseModel):
    codigo: str
    nombre: str
    rubro: str
    domicilio: str
    tipo: str
    estado_etiqueta: str
    vigente: bool
    vence_el: date | None
    url_verificacion: str
    qr_svg: str


def _svg(url: str) -> str:
    salida = io.BytesIO()
    segno.make(url, error="m").save(
        salida, kind="svg", scale=4, border=2, xmldecl=False, svgclass=None, lineclass=None
    )
    return salida.getvalue().decode()


@router.get("/{id_habilitacion}/certificado", response_model=CertificadoOut)
async def certificado(
    id_habilitacion: uuid.UUID, alcance: AlcanceDep, session: SessionDep, cfg: SettingsDep
) -> CertificadoOut:
    f = await _hacer(servicio.ficha(session, alcance, id_habilitacion))
    h = f.habilitacion
    url = f"{cfg.web_url.rstrip('/')}/verificar-habilitacion?codigo={h.codigo}"
    return CertificadoOut(
        codigo=h.codigo,
        nombre=h.nombre,
        rubro=h.rubro,
        domicilio=h.domicilio,
        tipo="Definitiva" if h.definitiva_en else "Provisoria",
        estado_etiqueta=ETIQUETA_HABILITACION.get(f.estado, f.estado),
        vigente=f.vigente,
        vence_el=h.vence_el,
        url_verificacion=url,
        qr_svg=_svg(url),
    )
