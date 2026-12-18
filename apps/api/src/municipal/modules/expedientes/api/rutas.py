"""API de expedientes: bandeja por oficina, carátula, actuaciones foliadas, pases y archivo.

Los permisos se controlan en la capa de aplicación (``servicio``); acá solo se traducen sus errores.
"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.asistente.application.circuito import hitos as hitos_de_compra
from municipal.modules.expedientes.application import servicio
from municipal.modules.expedientes.application.servicio import Alcance, NoExiste, Repetido
from municipal.modules.expedientes.domain.documento import leer_html
from municipal.modules.expedientes.domain.flujos import (
    ETIQUETA_REQUISITO,
    Clase,
    Flecha,
    PasoFlujo,
    Recorrido,
    Requisito,
    leer_condiciones,
    texto_requisito,
)
from municipal.modules.expedientes.domain.plazos import EstadoPlazo
from municipal.modules.expedientes.domain.reglas import (
    ETIQUETA_ACTUACION,
    ETIQUETA_ESTADO,
    MAX_ADJUNTOS,
    MAX_TOTAL_ADJUNTOS,
    TIPOS_ADJUNTO,
    EstadoExpediente,
    ExpedienteInvalido,
    SinPermisoExpediente,
    TipoActuacion,
    identificacion,
)
from municipal.modules.expedientes.infrastructure.models import (
    ActuacionModel,
    AdjuntoModel,
    ExpedienteModel,
    FlujoModel,
    IntegranteModel,
    OficinaModel,
    PaseModel,
    TipoTramiteModel,
)
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.domain.tiempo import hoy_local
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/expedientes", tags=["expedientes"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
MAX_BASE64 = 16 * 1024 * 1024  # por archivo, antes de decodificar


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await servicio.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ERRORES = (NoExiste, SinPermisoExpediente, ExpedienteInvalido)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoExpediente):
        return HTTPException(403, str(exc))
    if isinstance(exc, Repetido):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


# --- Esquemas ----------------------------------------------------------------------------------


class OficinaOut(BaseModel):
    codigo: str
    nombre: str
    letra: str | None
    activa: bool
    actualizado_en: datetime
    actualizado_por: str


def _oficina(f: OficinaModel) -> OficinaOut:
    return OficinaOut(
        codigo=f.codigo,
        nombre=f.nombre,
        letra=f.letra,
        activa=f.activa,
        actualizado_en=f.actualizado_en,
        actualizado_por=f.actualizado_por,
    )


class TipoTramiteOut(BaseModel):
    codigo: str
    nombre: str
    activo: bool
    conservacion_anios: int | None = None  # años que se guarda después de archivado


def _tipo(t: TipoTramiteModel) -> TipoTramiteOut:
    return TipoTramiteOut(
        codigo=t.codigo, nombre=t.nombre, activo=t.activo, conservacion_anios=t.conservacion_anios
    )


class FirmaOut(BaseModel):
    tiene_clave: bool
    obligatoria: bool
    bloqueada_hasta: datetime | None


async def _firma_out(session: AsyncSession, alcance: Alcance) -> FirmaOut:
    e = await servicio.estado_firma(session, alcance.actor)
    return FirmaOut(
        tiene_clave=e.tiene_clave, obligatoria=e.obligatoria, bloqueada_hasta=e.bloqueada_hasta
    )


class AccesoOut(BaseModel):
    gestiona: bool
    consulta_todo: bool
    participa: bool
    mis_oficinas: list[OficinaOut]
    oficinas: list[OficinaOut]  # todas (las inactivas, para mostrar nombres en el historial)
    archivo_max_mb: int
    max_adjuntos: int
    total_max_mb: int
    tipos_archivo: list[str]
    hoy: date  # fecha de hoy en Argentina (el año de la numeración automática)
    proximo_numero: int | None  # el que recibiría la próxima carátula; solo Mesa de Entradas
    tipos_tramite: list[TipoTramiteOut]  # activos, para la carátula
    firma: FirmaOut


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    """Qué ve el usuario. Responde también a quien no participa, para explicarle por qué."""
    todas = await servicio.listar_oficinas(session)
    hoy = _hoy()
    proximo = await servicio.proximo_numero(session, hoy.year) if alcance.gestiona else None
    return AccesoOut(
        gestiona=alcance.gestiona,
        consulta_todo=alcance.consulta_todo,
        participa=alcance.participa,
        mis_oficinas=[_oficina(o) for o in todas if o.codigo in alcance.oficinas],
        oficinas=[_oficina(o) for o in todas] if alcance.participa else [],
        archivo_max_mb=get_settings().expedientes_archivo_max_mb,
        max_adjuntos=MAX_ADJUNTOS,
        total_max_mb=MAX_TOTAL_ADJUNTOS // (1024 * 1024),
        tipos_archivo=sorted(TIPOS_ADJUNTO.values()),
        hoy=hoy,
        proximo_numero=proximo,
        tipos_tramite=[_tipo(t) for t in await servicio.listar_tipos(session, solo_activos=True)]
        if alcance.participa
        else [],
        firma=await _firma_out(session, alcance),
    )


class ConservacionOut(BaseModel):
    """Hasta cuándo se conserva un expediente archivado. Nada se borra solo."""

    anios: int | None  # None: el plazo de su tipo no está definido
    hasta: date | None
    cumplido: bool


class PlazoOut(BaseModel):
    """Plazo de la oficina que tiene el expediente, en días hábiles (lunes a viernes)."""

    dias: int
    vence: date
    restantes: int  # días hábiles que quedan (0 = vence hoy); si venció, los de atraso
    vencido: bool


class ExpedienteResumen(BaseModel):
    id: uuid.UUID
    identificacion: str
    numero: int
    letra: str
    anio: int
    numero_automatico: bool
    asunto: str
    fecha_caratula: date
    oficina_iniciadora: str
    oficina_actual: str
    estado: str
    estado_etiqueta: str
    ultimo_folio: int
    actualizado_en: datetime
    tipo_codigo: str | None
    plazo: PlazoOut | None = None
    archivado_en: datetime | None = None
    conservacion: ConservacionOut | None = None
    reservado: bool = False


def _conservacion(c: servicio.Conservacion | None) -> ConservacionOut | None:
    if c is None:
        return None
    return ConservacionOut(anios=c.anios, hasta=c.hasta, cumplido=c.cumplido)


def _plazo(p: EstadoPlazo | None) -> PlazoOut | None:
    if p is None:
        return None
    return PlazoOut(dias=p.dias, vence=p.vence, restantes=p.restantes, vencido=p.vencido)


def _resumen(
    e: ExpedienteModel,
    plazos: dict[uuid.UUID, EstadoPlazo] | None = None,
    conservaciones: dict[uuid.UUID, servicio.Conservacion] | None = None,
) -> ExpedienteResumen:
    return ExpedienteResumen(
        plazo=_plazo((plazos or {}).get(e.id)),
        archivado_en=e.archivado_en,
        reservado=e.reservado,
        conservacion=_conservacion((conservaciones or {}).get(e.id)),
        id=e.id,
        identificacion=identificacion(e.numero, e.letra, e.anio),
        numero=e.numero,
        letra=e.letra,
        anio=e.anio,
        numero_automatico=e.numero_automatico,
        asunto=e.asunto,
        fecha_caratula=e.fecha_caratula,
        oficina_iniciadora=e.oficina_iniciadora,
        oficina_actual=e.oficina_actual,
        estado=e.estado,
        estado_etiqueta=ETIQUETA_ESTADO[EstadoExpediente(e.estado)],
        ultimo_folio=e.ultimo_folio,
        actualizado_en=e.actualizado_en,
        tipo_codigo=e.tipo_codigo,
    )


class PaseOut(BaseModel):
    id: uuid.UUID
    actuacion_id: uuid.UUID
    desde_oficina: str
    hacia_oficina: str
    enviado_en: datetime
    enviado_por: str
    recibido_en: datetime | None
    recibido_por: str | None
    anulado_en: datetime | None
    anulado_por: str | None
    motivo_anulacion: str
    devolucion: bool


def _pase(p: PaseModel) -> PaseOut:
    return PaseOut(
        id=p.id,
        actuacion_id=p.actuacion_id,
        desde_oficina=p.desde_oficina,
        hacia_oficina=p.hacia_oficina,
        enviado_en=p.enviado_en,
        enviado_por=p.enviado_por,
        recibido_en=p.recibido_en,
        recibido_por=p.recibido_por,
        anulado_en=p.anulado_en,
        anulado_por=p.anulado_por,
        motivo_anulacion=p.motivo_anulacion,
        devolucion=p.devolucion,
    )


class ConPase(BaseModel):
    expediente: ExpedienteResumen
    pase: PaseOut


class BandejaOut(BaseModel):
    en_mi_oficina: list[ExpedienteResumen]
    para_recibir: list[ConPase]
    enviados: list[ConPase]


@router.get("/bandeja", response_model=BandejaOut)
async def bandeja(alcance: AlcanceDep, session: SessionDep) -> BandejaOut:
    try:
        b = await servicio.bandeja(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    plazos = await servicio.plazos_de(session, b.en_mi_oficina)
    return BandejaOut(
        en_mi_oficina=[_resumen(e, plazos) for e in b.en_mi_oficina],
        para_recibir=[ConPase(expediente=_resumen(e), pase=_pase(p)) for e, p in b.para_recibir],
        enviados=[ConPase(expediente=_resumen(e), pase=_pase(p)) for e, p in b.enviados],
    )


class ResumenBandejaOut(BaseModel):
    participa: bool
    en_mi_oficina: int
    para_recibir: int
    vencidos: int  # en mis oficinas, con el plazo del paso vencido


@router.get("/bandeja/resumen", response_model=ResumenBandejaOut)
async def resumen_bandeja(alcance: AlcanceDep, session: SessionDep) -> ResumenBandejaOut:
    """Para el tablero de inicio. Responde también a quien no participa."""
    cuentas = await servicio.contar_bandeja(session, alcance)
    return ResumenBandejaOut(participa=alcance.participa, **cuentas)


@router.get("/archivo", response_model=list[ExpedienteResumen])
async def archivo(
    alcance: AlcanceDep, session: SessionDep, cumplidos: bool = False
) -> list[ExpedienteResumen]:
    """Archivados con su plazo de conservación (Mesa de Entradas y quien consulta todo).
    `cumplidos`: solo los que ya pasaron el plazo. Nada se borra."""
    try:
        filas = await servicio.listar_archivo(session, alcance, cumplidos)
    except ERRORES as exc:
        raise _error(exc) from exc
    cons = {e.id: c for e, c in filas}
    return [_resumen(e, conservaciones=cons) for e, _ in filas]


@router.get("", response_model=list[ExpedienteResumen])
async def buscar(
    alcance: AlcanceDep,
    session: SessionDep,
    q: Annotated[str, Query(max_length=100)] = "",
    estado: Annotated[str, Query(max_length=12)] = "",
    oficina: Annotated[str, Query(max_length=12)] = "",
) -> list[ExpedienteResumen]:
    try:
        filas = await servicio.buscar(session, alcance, consulta=q, estado=estado, oficina=oficina)
    except ERRORES as exc:
        raise _error(exc) from exc
    plazos = await servicio.plazos_de(session, filas)
    conservaciones = await servicio.conservacion_de(session, filas)
    return [_resumen(e, plazos, conservaciones) for e in filas]


class CaratulaIn(BaseModel):
    """Sin número, el sistema lo asigna (con el año y la fecha de hoy). Con número: expediente
    que ya viene del sistema anterior, y entonces el año y la fecha son obligatorios."""

    numero: int | None = None
    # Con número automático se toma la de la oficina iniciadora si la tiene cargada.
    letra: str = Field(default="", max_length=10)
    anio: int | None = None
    asunto: str = Field(max_length=1000)
    fecha_caratula: date | None = None
    oficina_iniciadora: str = Field(max_length=12)
    fojas_iniciales: int = 0
    # Tipo de trámite (Compra…). Vacío: sin tipo, el pase es libre como antes.
    tipo: str | None = Field(default=None, max_length=12)


@router.post("", response_model=ExpedienteResumen, status_code=201)
async def caratular(
    cuerpo: CaratulaIn, alcance: AlcanceDep, session: SessionDep
) -> ExpedienteResumen:
    try:
        fila = await servicio.caratular(
            session,
            alcance,
            numero=cuerpo.numero,
            letra=cuerpo.letra,
            anio=cuerpo.anio,
            asunto=cuerpo.asunto,
            fecha=cuerpo.fecha_caratula,
            fojas_iniciales=cuerpo.fojas_iniciales,
            oficina_iniciadora=cuerpo.oficina_iniciadora,
            hoy=_hoy(),
            tipo=cuerpo.tipo or None,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _resumen(fila)


class AdjuntoOut(BaseModel):
    id: uuid.UUID
    nombre_archivo: str
    tipo: str
    tamano: int


class TramoOut(BaseModel):
    texto: str
    negrita: bool
    cursiva: bool
    subrayado: bool


class BloqueOut(BaseModel):
    """Un párrafo o ítem de lista de un texto con formato."""

    alineacion: str  # izquierda, centro, derecha, justificado
    sangria: bool
    lista: str | None  # None, «viñetas» o «numerada»
    numero: int
    tramos: list[TramoOut]


class ActuacionOut(BaseModel):
    id: uuid.UUID
    orden: int
    tipo: str
    tipo_etiqueta: str
    oficina_codigo: str
    texto: str
    fojas: int
    folio_desde: int | None
    folio_hasta: int | None
    autor_nombre: str
    creada_en: datetime
    adjuntos: list[AdjuntoOut]
    firmada: bool  # firmada electrónicamente con la clave de firma de su autor
    huella: str | None  # SHA-256 encadenado (integridad)
    # Texto con formato, para mostrarlo; None si es texto plano (se muestra `texto`).
    bloques: list[BloqueOut] | None = None
    # El mismo formato en HTML (armado por el sistema), para abrirlo en el editor como modelo.
    formato: str | None = None


def _bloques(formato: str | None) -> list[BloqueOut] | None:
    if not formato:
        return None
    return [
        BloqueOut(
            alineacion=b.alineacion,
            sangria=b.sangria,
            lista=b.lista,
            numero=b.numero,
            tramos=[
                TramoOut(texto=t.texto, negrita=t.negrita, cursiva=t.cursiva, subrayado=t.subrayado)
                for t in b.tramos
            ],
        )
        for b in leer_html(formato)
    ]


def _actuacion(a: ActuacionModel, adjuntos: list[AdjuntoModel]) -> ActuacionOut:
    return ActuacionOut(
        id=a.id,
        orden=a.orden,
        tipo=a.tipo,
        tipo_etiqueta=ETIQUETA_ACTUACION[TipoActuacion(a.tipo)],
        oficina_codigo=a.oficina_codigo,
        texto=a.texto,
        fojas=a.fojas,
        folio_desde=a.folio_desde,
        folio_hasta=a.folio_hasta,
        autor_nombre=a.autor_nombre,
        creada_en=a.creada_en,
        adjuntos=[
            AdjuntoOut(id=x.id, nombre_archivo=x.nombre_archivo, tipo=x.tipo, tamano=x.tamano)
            for x in adjuntos
        ],
        firmada=a.firmada,
        huella=a.huella,
        bloques=_bloques(a.formato),
        formato=a.formato,
    )


class AccionesOut(BaseModel):
    """Qué botones corresponden a este usuario. La API vuelve a controlar cada acción."""

    actuar: bool
    recibir: bool
    anular_pase: bool
    desarchivar: bool
    asignar_tipo: bool  # sin tipo de trámite: Mesa de Entradas o la oficina que lo tiene
    devolver: bool  # con flujo: a una oficina anterior
    vincular: bool = False  # la oficina que lo tiene o Mesa de Entradas
    agregar: bool = False  # la oficina que lo tiene
    desagregar: bool = False  # Mesa de Entradas, si está agregado a otro


class VinculoOut(BaseModel):
    id: uuid.UUID
    expediente_id: uuid.UUID
    identificacion: str
    asunto: str
    sentido: str  # vinculo | agregado_aqui | agregado_a
    motivo: str
    creado_en: datetime
    creado_por: str


class RequisitoOut(BaseModel):
    clave: str
    texto: str
    cumplido: bool


class PasoFlujoOut(BaseModel):
    orden: int
    oficina: str
    tarea: str
    estado: str  # hecho | actual | pendiente


class CondicionOut(BaseModel):
    requisito: str
    oficina: str | None = None


class NodoOut(BaseModel):
    """Una caja del recorrido dibujado."""

    orden: int
    clase: str  # inicio | paso | decision | fin
    oficina: str | None  # en un paso: None = la oficina que inicia
    tarea: str  # en una decisión, la pregunta
    requisitos: list[str]  # cómo se leen («Tiene la aprobación de Intendencia»)
    condiciones: list[CondicionOut]  # los mismos, para editarlos
    plazo_dias: int | None = None
    x: int | None = None
    y: int | None = None


class FlechaOut(BaseModel):
    desde: int
    hacia: int
    etiqueta: str = ""


class DibujoOut(BaseModel):
    nodos: list[NodoOut]
    flechas: list[FlechaOut]


def _dibujo(r: Recorrido, nombres: dict[str, str]) -> DibujoOut:
    return DibujoOut(
        nodos=[
            NodoOut(
                orden=n.orden,
                clase=n.clase.value,
                oficina=n.oficina,
                tarea=n.tarea,
                requisitos=[
                    texto_requisito(c, nombres, n.oficina or "", True) for c in n.condiciones
                ],
                condiciones=[CondicionOut(**c.a_json()) for c in n.condiciones],
                plazo_dias=n.plazo_dias,
                x=n.x,
                y=n.y,
            )
            for n in r.en_orden()
        ],
        flechas=[FlechaOut(desde=f.desde, hacia=f.hacia, etiqueta=f.etiqueta) for f in r.flechas],
    )


class CaminoOut(BaseModel):
    paso: int | None  # None = termina el recorrido
    oficina: str | None
    tarea: str | None
    respuestas: str
    listo: bool


class FlujoOut(BaseModel):
    tipo_codigo: str
    tipo_nombre: str
    version: int
    paso_actual: int
    pasos: list[PasoFlujoOut]
    requisitos: list[RequisitoOut]
    siguiente: str | None
    siguiente_tarea: str | None
    listo_para_pasar: bool
    devolver_a: list[str]
    falta_aprobacion_aqui: bool
    plazo: PlazoOut | None
    caminos: list[CaminoOut] = []  # solo si el próximo pase depende de una decisión
    dibujo: DibujoOut | None = None


def _flujo(f: servicio.EstadoFlujo, nombres: dict[str, str] | None = None) -> FlujoOut:
    return FlujoOut(
        tipo_codigo=f.tipo_codigo,
        tipo_nombre=f.tipo_nombre,
        version=f.version,
        paso_actual=f.paso_actual,
        pasos=[
            PasoFlujoOut(orden=p.orden, oficina=p.oficina, tarea=p.tarea, estado=p.estado)
            for p in f.pasos
        ],
        requisitos=[
            RequisitoOut(clave=r.clave, texto=r.texto, cumplido=r.cumplido) for r in f.requisitos
        ],
        siguiente=f.siguiente,
        siguiente_tarea=f.siguiente_tarea,
        listo_para_pasar=f.listo_para_pasar,
        devolver_a=f.devolver_a,
        falta_aprobacion_aqui=f.falta_aprobacion_aqui,
        plazo=_plazo(f.plazo),
        caminos=[
            CaminoOut(
                paso=c.paso,
                oficina=c.oficina,
                tarea=c.tarea,
                respuestas=c.respuestas,
                listo=c.listo,
            )
            for c in f.caminos
        ],
        dibujo=_dibujo(f.recorrido, nombres or {}) if f.recorrido is not None else None,
    )


class ReservaOut(BaseModel):
    motivo: str
    por: str
    desde: datetime


class DetalleOut(BaseModel):
    expediente: ExpedienteResumen
    reserva: ReservaOut | None = None
    vinculos: list[VinculoOut] = Field(default_factory=list)
    fojas_iniciales: int
    creado_por: str
    creado_en: datetime
    actuaciones: list[ActuacionOut]
    pases: list[PaseOut]
    pase_pendiente: PaseOut | None
    acciones: AccionesOut
    flujo: FlujoOut | None


def _detalle(
    d: servicio.Detalle,
    alcance: Alcance,
    flujo: servicio.EstadoFlujo | None,
    conservaciones: dict[uuid.UUID, servicio.Conservacion],
    vinculos: list[servicio.Vinculo],
    nombres: dict[str, str] | None = None,
) -> DetalleOut:
    e = d.expediente
    pendiente = d.pase_pendiente
    actua = e.estado == EstadoExpediente.EN_OFICINA and e.oficina_actual in alcance.oficinas
    return DetalleOut(
        expediente=_resumen(e, conservaciones=conservaciones),
        reserva=ReservaOut(
            motivo=e.reservado_motivo or "", por=e.reservado_por or "", desde=e.reservado_en
        )
        if e.reservado and e.reservado_en is not None
        else None,
        vinculos=[
            VinculoOut(
                id=v.fila.id,
                expediente_id=v.otro.id,
                identificacion=identificacion(v.otro.numero, v.otro.letra, v.otro.anio),
                asunto=v.otro.asunto,
                sentido=v.sentido,
                motivo=v.fila.motivo,
                creado_en=v.fila.creado_en,
                creado_por=v.fila.creado_por,
            )
            for v in vinculos
        ],
        fojas_iniciales=e.fojas_iniciales,
        creado_por=e.creado_por,
        creado_en=e.creado_en,
        actuaciones=[_actuacion(a, d.adjuntos.get(a.id, [])) for a in d.actuaciones],
        pases=[_pase(p) for p in d.pases],
        pase_pendiente=_pase(pendiente) if pendiente else None,
        flujo=_flujo(flujo, nombres) if flujo else None,
        acciones=AccionesOut(
            actuar=actua,
            asignar_tipo=e.tipo_codigo is None
            and e.estado == EstadoExpediente.EN_OFICINA
            and (actua or alcance.gestiona),
            devolver=actua and flujo is not None and bool(flujo.devolver_a),
            recibir=pendiente is not None and pendiente.hacia_oficina in alcance.oficinas,
            anular_pase=pendiente is not None
            and (alcance.gestiona or pendiente.desde_oficina in alcance.oficinas),
            desarchivar=e.estado == EstadoExpediente.ARCHIVADO and alcance.gestiona,
            vincular=alcance.gestiona or actua,
            agregar=actua,
            desagregar=e.estado == EstadoExpediente.AGREGADO and alcance.gestiona,
        ),
    )


async def _respuesta_detalle(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> DetalleOut:
    d = await servicio.detalle(session, alcance, id_expediente)
    flujo = await servicio.estado_flujo(session, alcance, d.expediente, hitos_de_compra)
    conservaciones = await servicio.conservacion_de(session, [d.expediente])
    vinculos = await servicio.vinculos(session, alcance, d.expediente)
    nombres = (
        {o.codigo: o.nombre for o in await servicio.listar_oficinas(session)} if flujo else None
    )
    return _detalle(d, alcance, flujo, conservaciones, vinculos, nombres)


@router.get("/{id_expediente}", response_model=DetalleOut)
async def ver(id_expediente: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> DetalleOut:
    try:
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


class ArchivoIn(BaseModel):
    nombre_archivo: str = Field(max_length=300)
    contenido_base64: str = Field(max_length=MAX_BASE64)


class ActuacionIn(BaseModel):
    texto: str = Field(max_length=40_000)
    # HTML del editor (negrita, alineación, sangría, listas). Si viene, el texto sale de acá.
    formato: str | None = Field(default=None, max_length=200_000)
    fojas: int = 1
    archivos: list[ArchivoIn] = Field(default_factory=list, max_length=MAX_ADJUNTOS)
    aprobacion: bool = False  # el OK de la oficina (un flujo puede exigirlo para el pase)
    # Clave de firma: la actuación queda firmada electrónicamente. No se guarda ni se loguea.
    clave_firma: str | None = Field(default=None, max_length=128)


@router.post("/{id_expediente}/actuaciones", response_model=DetalleOut, status_code=201)
async def agregar_actuacion(
    id_expediente: uuid.UUID, cuerpo: ActuacionIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    archivos: list[servicio.ArchivoRecibido] = []
    for a in cuerpo.archivos:
        try:
            contenido = base64.b64decode(a.contenido_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(422, f"{a.nombre_archivo[:150]}: el archivo llegó dañado.") from exc
        archivos.append(servicio.ArchivoRecibido(a.nombre_archivo, contenido))
    try:
        await servicio.agregar_actuacion(
            session,
            alcance,
            id_expediente,
            contenido=cuerpo.texto,
            fojas=cuerpo.fojas,
            archivos=archivos,
            tamano_maximo=get_settings().expedientes_archivo_max_mb * 1024 * 1024,
            aprobacion=cuerpo.aprobacion,
            clave_firma=cuerpo.clave_firma,
            formato=cuerpo.formato,
        )
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


class PaseIn(BaseModel):
    hacia_oficina: str = Field(max_length=12)
    texto: str = Field(max_length=8000)
    fojas: int = 1
    # Clave de firma: la actuación queda firmada electrónicamente. No se guarda ni se loguea.
    clave_firma: str | None = Field(default=None, max_length=128)
    # Si el recorrido tiene una decisión: el paso de la rama elegida (CaminoOut.paso).
    paso_destino: int | None = None


@router.post("/{id_expediente}/pases", response_model=DetalleOut, status_code=201)
async def dar_pase(
    id_expediente: uuid.UUID, cuerpo: PaseIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await servicio.dar_pase(
            session,
            alcance,
            id_expediente,
            destino=cuerpo.hacia_oficina,
            contenido=cuerpo.texto,
            fojas=cuerpo.fojas,
            hitos=hitos_de_compra,
            clave_firma=cuerpo.clave_firma,
            paso_destino=cuerpo.paso_destino,
        )
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


class DevolucionIn(BaseModel):
    hacia_oficina: str = Field(max_length=12)
    motivo: str = Field(max_length=8000)
    fojas: int = 1
    # Clave de firma: la actuación queda firmada electrónicamente. No se guarda ni se loguea.
    clave_firma: str | None = Field(default=None, max_length=128)


@router.post("/{id_expediente}/devoluciones", response_model=DetalleOut, status_code=201)
async def devolver(
    id_expediente: uuid.UUID, cuerpo: DevolucionIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await servicio.devolver(
            session,
            alcance,
            id_expediente,
            destino=cuerpo.hacia_oficina,
            motivo=cuerpo.motivo,
            fojas=cuerpo.fojas,
            clave_firma=cuerpo.clave_firma,
        )
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


class TipoIn(BaseModel):
    tipo: str = Field(max_length=12)


@router.put("/{id_expediente}/tipo", response_model=DetalleOut)
async def asignar_tipo(
    id_expediente: uuid.UUID, cuerpo: TipoIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await servicio.asignar_tipo(session, alcance, id_expediente, cuerpo.tipo)
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/{id_expediente}/pases/{id_pase}/recibir", response_model=DetalleOut)
async def recibir(
    id_expediente: uuid.UUID, id_pase: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await servicio.recibir(session, alcance, id_expediente, id_pase)
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)
    # Clave de firma: la actuación queda firmada electrónicamente. No se guarda ni se loguea.
    clave_firma: str | None = Field(default=None, max_length=128)


@router.post("/{id_expediente}/pases/{id_pase}/anular", response_model=DetalleOut)
async def anular_pase(
    id_expediente: uuid.UUID,
    id_pase: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> DetalleOut:
    try:
        await servicio.anular_pase(session, alcance, id_expediente, id_pase, cuerpo.motivo)
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/{id_expediente}/archivar", response_model=DetalleOut)
async def archivar(
    id_expediente: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await servicio.archivar(session, alcance, id_expediente, cuerpo.motivo, cuerpo.clave_firma)
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/{id_expediente}/desarchivar", response_model=DetalleOut)
async def desarchivar(
    id_expediente: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await servicio.desarchivar(
            session, alcance, id_expediente, cuerpo.motivo, cuerpo.clave_firma
        )
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.get("/{id_expediente}/adjuntos/{id_adjunto}")
async def descargar(
    id_expediente: uuid.UUID, id_adjunto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        fila = await servicio.adjunto(session, alcance, id_expediente, id_adjunto)
    except ERRORES as exc:
        raise _error(exc) from exc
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


@router.get("/{id_expediente}/pdf")
async def descargar_pdf(
    id_expediente: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    """El expediente completo en un solo PDF: carátula, índice, pases, actuaciones y archivos."""
    try:
        caratula, contenido = await servicio.expediente_pdf(
            session, alcance, id_expediente, get_settings().municipio_timezone
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="expediente-{caratula}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/{id_expediente}/actuaciones/{id_actuacion}/nota.{formato}")
async def descargar_nota(
    id_expediente: uuid.UUID,
    id_actuacion: uuid.UUID,
    formato: Literal["pdf", "docx"],
    alcance: AlcanceDep,
    session: SessionDep,
) -> Response:
    """Una actuación sola en PDF (para imprimir o mandar) o en Word (copia para editar aparte)."""
    try:
        archivo = await servicio.nota_descargable(
            session,
            alcance,
            id_expediente,
            id_actuacion,
            formato,
            get_settings().municipio_timezone,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(
        content=archivo.contenido,
        media_type=archivo.tipo_mime,
        headers={
            "Content-Disposition": f'attachment; filename="{archivo.nombre}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


class VincularIn(BaseModel):
    expediente: str = Field(max_length=40)  # número completo del otro: 12-INT-2026
    motivo: str = Field(max_length=2000)
    clave_firma: str | None = Field(default=None, max_length=128)


@router.post("/{id_expediente}/vinculos", response_model=DetalleOut, status_code=201)
async def vincular(
    id_expediente: uuid.UUID, cuerpo: VincularIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    """Anota que otro expediente está relacionado con este. Cada uno sigue su camino."""
    try:
        await servicio.vincular(session, alcance, id_expediente, cuerpo.expediente, cuerpo.motivo)
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/{id_expediente}/vinculos/{id_vinculo}/quitar", response_model=DetalleOut)
async def desvincular(
    id_expediente: uuid.UUID,
    id_vinculo: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> DetalleOut:
    try:
        await servicio.desvincular(session, alcance, id_expediente, id_vinculo, cuerpo.motivo)
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/{id_expediente}/agregados", response_model=DetalleOut, status_code=201)
async def agregar_expediente(
    id_expediente: uuid.UUID, cuerpo: VincularIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    """Une otro expediente (que está en la misma oficina) a este."""
    try:
        await servicio.agregar_expediente(
            session, alcance, id_expediente, cuerpo.expediente, cuerpo.motivo, cuerpo.clave_firma
        )
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/{id_expediente}/desagregar", response_model=DetalleOut)
async def desagregar(
    id_expediente: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    """Mesa de Entradas separa un expediente agregado; vuelve a circular solo."""
    try:
        await servicio.desagregar(
            session, alcance, id_expediente, cuerpo.motivo, cuerpo.clave_firma
        )
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


class ReservaIn(BaseModel):
    reservado: bool
    motivo: str = Field(max_length=2000)


@router.put("/{id_expediente}/reserva", response_model=DetalleOut)
async def reservar(
    id_expediente: uuid.UUID, cuerpo: ReservaIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    """Mesa de Entradas marca o desmarca el expediente como reservado (con motivo)."""
    try:
        await servicio.marcar_reservado(
            session, alcance, id_expediente, cuerpo.reservado, cuerpo.motivo
        )
        return await _respuesta_detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc


class IntegridadOut(BaseModel):
    integro: bool
    problemas: list[str]
    actuaciones: int


@router.get("/{id_expediente}/integridad", response_model=IntegridadOut)
async def integridad(
    id_expediente: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> IntegridadOut:
    """Recalcula las huellas de las actuaciones y de los archivos."""
    try:
        problemas = await servicio.verificar_integridad(session, alcance, id_expediente)
        d = await servicio.detalle(session, alcance, id_expediente)
    except ERRORES as exc:
        raise _error(exc) from exc
    return IntegridadOut(integro=not problemas, problemas=problemas, actuaciones=len(d.actuaciones))


class ClaveFirmaIn(BaseModel):
    actual: str | None = Field(default=None, max_length=128)
    nueva: str = Field(max_length=256)
    repetida: str = Field(max_length=256)


firma_router = APIRouter(prefix="/api/v1/expedientes-firma", tags=["expedientes"])


@firma_router.get("", response_model=FirmaOut)
async def mi_firma(alcance: AlcanceDep, session: SessionDep) -> FirmaOut:
    return await _firma_out(session, alcance)


@firma_router.put("", response_model=FirmaOut)
async def guardar_clave(cuerpo: ClaveFirmaIn, alcance: AlcanceDep, session: SessionDep) -> FirmaOut:
    try:
        await servicio.guardar_clave_firma(
            session, alcance, actual=cuerpo.actual, nueva=cuerpo.nueva, repetida=cuerpo.repetida
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _firma_out(session, alcance)


# --- Configuración: oficinas e integrantes (Mesa de Entradas) ----------------------------------

config_router = APIRouter(prefix="/api/v1/expedientes-config", tags=["expedientes"])


def _hoy() -> date:
    return hoy_local(get_settings().municipio_timezone)


class LogoOut(BaseModel):
    clave: str  # «notas» o «decretos»
    cargado: bool
    actualizado_por: str | None
    actualizado_en: datetime | None


class LogoIn(BaseModel):
    contenido_base64: str = Field(max_length=3_000_000)


@config_router.get("/membrete", response_model=list[LogoOut])
async def membrete(alcance: AlcanceDep, session: SessionDep) -> list[LogoOut]:
    try:
        estado = await servicio.estado_membrete(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        LogoOut(
            clave=e.clave,
            cargado=e.cargado,
            actualizado_por=e.actualizado_por,
            actualizado_en=e.actualizado_en,
        )
        for e in estado
    ]


@config_router.get("/membrete/{clave}.png")
async def ver_logo(clave: str, alcance: AlcanceDep, session: SessionDep) -> Response:
    try:
        imagen = await servicio.logo_membrete(session, alcance, clave)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(
        content=imagen,
        media_type="image/png",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )


@config_router.put("/membrete/{clave}", status_code=204)
async def subir_logo(clave: str, cuerpo: LogoIn, alcance: AlcanceDep, session: SessionDep) -> None:
    try:
        contenido = base64.b64decode(cuerpo.contenido_base64, validate=True)
    except ValueError as exc:
        raise HTTPException(422, "No se pudo leer la imagen.") from exc
    try:
        await servicio.guardar_logo(session, alcance, clave, contenido)
    except ERRORES as exc:
        raise _error(exc) from exc


@config_router.delete("/membrete/{clave}", status_code=204)
async def quitar_logo(clave: str, alcance: AlcanceDep, session: SessionDep) -> None:
    try:
        await servicio.quitar_logo(session, alcance, clave)
    except ERRORES as exc:
        raise _error(exc) from exc


class NumeracionOut(BaseModel):
    anio: int
    proximo: int


class NumeracionIn(BaseModel):
    anio: int
    proximo: int


@config_router.get("/numeracion", response_model=NumeracionOut)
async def numeracion(
    alcance: AlcanceDep, session: SessionDep, anio: int | None = None
) -> NumeracionOut:
    if not alcance.gestiona:
        raise HTTPException(403, "Solo Mesa de Entradas ve la numeración.")
    a = anio or _hoy().year
    return NumeracionOut(anio=a, proximo=await servicio.proximo_numero(session, a))


@config_router.put("/numeracion", response_model=NumeracionOut)
async def fijar_numeracion(
    cuerpo: NumeracionIn, alcance: AlcanceDep, session: SessionDep
) -> NumeracionOut:
    try:
        await servicio.fijar_proximo_numero(
            session, alcance, anio=cuerpo.anio, proximo=cuerpo.proximo, hoy=_hoy()
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return NumeracionOut(
        anio=cuerpo.anio, proximo=await servicio.proximo_numero(session, cuerpo.anio)
    )


class PasoConfigOut(BaseModel):
    orden: int
    oficina: str | None  # None = la oficina que inicia
    tarea: str
    requisitos: list[str]  # cómo se leen («Tiene la aprobación de Intendencia»)
    plazo_dias: int | None = None  # días hábiles; None = sin plazo


class FlujoConfigOut(BaseModel):
    id: uuid.UUID
    tipo: TipoTramiteOut
    version: int
    pasos: list[PasoConfigOut]  # los pasos en orden de lectura (sin inicio, decisiones ni fin)
    dibujo: DibujoOut


class RecorridosOut(BaseModel):
    puede_editar: bool  # Mesa de Entradas
    flujos: list[FlujoConfigOut]


def _flujo_config(
    t: TipoTramiteModel, f: FlujoModel, r: Recorrido, nombres: dict[str, str]
) -> FlujoConfigOut:
    return FlujoConfigOut(
        id=f.id,
        tipo=_tipo(t),
        version=f.version,
        pasos=[
            PasoConfigOut(
                orden=p.orden,
                oficina=p.oficina,
                tarea=p.tarea,
                requisitos=[
                    texto_requisito(c, nombres, p.oficina or "", True) for c in p.condiciones
                ],
                plazo_dias=p.plazo_dias,
            )
            for p in r.en_orden()
            if p.clase == Clase.PASO
        ],
        dibujo=_dibujo(r, nombres),
    )


@config_router.get("/flujos", response_model=list[FlujoConfigOut])
async def flujos(alcance: AlcanceDep, session: SessionDep) -> list[FlujoConfigOut]:
    """Tipos de trámite con su flujo vigente. Lo consulta quien participa en expedientes."""
    return (await recorridos(alcance, session)).flujos


@config_router.get("/recorridos", response_model=RecorridosOut)
async def recorridos(alcance: AlcanceDep, session: SessionDep) -> RecorridosOut:
    """Los recorridos de cada tipo, para verlos o (Mesa de Entradas) editarlos en el lienzo."""
    if not alcance.participa:
        raise HTTPException(403, servicio.SIN_ACCESO)
    nombres = {o.codigo: o.nombre for o in await servicio.listar_oficinas(session)}
    return RecorridosOut(
        puede_editar=alcance.gestiona,
        flujos=[
            _flujo_config(t, f, r, nombres) for t, f, r in await servicio.flujos_vigentes(session)
        ],
    )


class OpcionRequisitoOut(BaseModel):
    clave: str
    texto: str
    lleva_oficina: bool  # la aprobación dice de qué oficina


@config_router.get("/recorridos/requisitos", response_model=list[OpcionRequisitoOut])
async def requisitos_posibles(alcance: AlcanceDep) -> list[OpcionRequisitoOut]:
    """Lo que se puede pedir en un paso: solo lo que el sistema comprueba solo."""
    if not alcance.participa:
        raise HTTPException(403, servicio.SIN_ACCESO)
    return [
        OpcionRequisitoOut(
            clave=r.value,
            texto=ETIQUETA_REQUISITO[r][0].replace("{oficina}", "una oficina"),
            lleva_oficina=r == Requisito.APROBACION,
        )
        for r in Requisito
    ]


class TipoNuevoIn(BaseModel):
    codigo: str = Field(max_length=20)
    nombre: str = Field(max_length=120)


class TipoCambioIn(BaseModel):
    nombre: str = Field(max_length=120)
    activo: bool


@config_router.post("/tipos", response_model=FlujoConfigOut, status_code=201)
async def crear_tipo(
    cuerpo: TipoNuevoIn, alcance: AlcanceDep, session: SessionDep
) -> FlujoConfigOut:
    """Mesa de Entradas crea un tipo de trámite con un recorrido mínimo para dibujar."""
    try:
        t = await servicio.crear_tipo(session, alcance, cuerpo.codigo, cuerpo.nombre)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _vigente_config(session, t.codigo)


@config_router.put("/tipos/{codigo}", response_model=TipoTramiteOut)
async def cambiar_tipo(
    codigo: str, cuerpo: TipoCambioIn, alcance: AlcanceDep, session: SessionDep
) -> TipoTramiteOut:
    try:
        return _tipo(
            await servicio.cambiar_tipo(session, alcance, codigo, cuerpo.nombre, cuerpo.activo)
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class NodoIn(BaseModel):
    orden: int = Field(ge=1, le=9999)
    clase: str = Field(max_length=10)
    oficina: str | None = Field(default=None, max_length=12)
    tarea: str = Field(max_length=400)
    condiciones: list[CondicionOut] = Field(default_factory=list, max_length=20)
    plazo_dias: int | None = None
    x: int | None = Field(default=None, ge=-100000, le=100000)
    y: int | None = Field(default=None, ge=-100000, le=100000)


class FlechaIn(BaseModel):
    desde: int
    hacia: int
    etiqueta: str = Field(default="", max_length=80)


class RecorridoIn(BaseModel):
    version_base: int
    nodos: list[NodoIn] = Field(max_length=200)
    flechas: list[FlechaIn] = Field(max_length=400)


class GuardadoOut(BaseModel):
    version_nueva: bool
    flujo: FlujoConfigOut


async def _vigente_config(session: AsyncSession, codigo: str) -> FlujoConfigOut:
    nombres = {o.codigo: o.nombre for o in await servicio.listar_oficinas(session)}
    for t, f, r in await servicio.flujos_vigentes(session):
        if t.codigo == codigo:
            return _flujo_config(t, f, r, nombres)
    raise HTTPException(404, "Ese tipo de trámite no existe.")


@config_router.put("/recorridos/{codigo}", response_model=GuardadoOut)
async def guardar_recorrido(
    codigo: str, cuerpo: RecorridoIn, alcance: AlcanceDep, session: SessionDep
) -> GuardadoOut:
    """Mesa de Entradas guarda el recorrido dibujado de un tipo de trámite."""
    try:
        r = Recorrido(
            tuple(
                PasoFlujo(
                    n.orden,
                    n.oficina or None,
                    n.tarea,
                    leer_condiciones([c.model_dump(exclude_none=True) for c in n.condiciones]),
                    n.plazo_dias,
                    _clase(n.clase),
                    n.x,
                    n.y,
                )
                for n in cuerpo.nodos
            ),
            tuple(Flecha(f.desde, f.hacia, f.etiqueta) for f in cuerpo.flechas),
        )
        if not r.flechas or len(cuerpo.flechas) == 0:
            raise ExpedienteInvalido("Uní las cajas con flechas.")
        g = await servicio.guardar_recorrido(session, alcance, codigo, cuerpo.version_base, r)
    except ERRORES as exc:
        raise _error(exc) from exc
    return GuardadoOut(version_nueva=g.version_nueva, flujo=await _vigente_config(session, codigo))


def _clase(valor: str) -> Clase:
    try:
        return Clase(valor)
    except ValueError as exc:
        raise ExpedienteInvalido("Hay una caja de un tipo desconocido.") from exc


class ConservacionIn(BaseModel):
    tipo: str | None = Field(default=None, max_length=12)  # None = expedientes sin tipo
    anios: int | None = None  # vacío = sin definir


class ConservacionSinTipoOut(BaseModel):
    sin_tipo_anios: int | None


@config_router.get("/conservacion", response_model=ConservacionSinTipoOut)
async def conservacion(alcance: AlcanceDep, session: SessionDep) -> ConservacionSinTipoOut:
    """Años de conservación de los expedientes sin tipo (los de cada tipo vienen en /flujos)."""
    if not alcance.participa:
        raise HTTPException(403, servicio.SIN_ACCESO)
    return ConservacionSinTipoOut(sin_tipo_anios=await servicio.conservacion_sin_tipo(session))


@config_router.put("/conservacion", response_model=ConservacionSinTipoOut)
async def fijar_conservacion(
    cuerpo: ConservacionIn, alcance: AlcanceDep, session: SessionDep
) -> ConservacionSinTipoOut:
    """Mesa de Entradas carga los años que se conserva un tipo de trámite (o los sin tipo)."""
    try:
        await servicio.fijar_conservacion(session, alcance, cuerpo.tipo, cuerpo.anios)
    except ERRORES as exc:
        raise _error(exc) from exc
    return ConservacionSinTipoOut(sin_tipo_anios=await servicio.conservacion_sin_tipo(session))


class PlazoIn(BaseModel):
    dias: int | None = None  # vacío = sin plazo


class PlazoPasoOut(BaseModel):
    orden: int
    plazo_dias: int | None


@config_router.put("/flujos/{id_flujo}/pasos/{orden}/plazo", response_model=PlazoPasoOut)
async def fijar_plazo(
    id_flujo: uuid.UUID, orden: int, cuerpo: PlazoIn, alcance: AlcanceDep, session: SessionDep
) -> PlazoPasoOut:
    """Mesa de Entradas carga el plazo (días hábiles) de un paso del recorrido."""
    try:
        paso = await servicio.fijar_plazo(session, alcance, id_flujo, orden, cuerpo.dias)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PlazoPasoOut(orden=paso.orden, plazo_dias=paso.plazo_dias)


class OficinaIn(BaseModel):
    codigo: str = Field(max_length=20)
    nombre: str = Field(max_length=200)
    letra: str | None = Field(default=None, max_length=10)


class OficinaCambio(BaseModel):
    nombre: str = Field(max_length=200)
    activa: bool
    letra: str | None = Field(default=None, max_length=10)


@config_router.get("/oficinas", response_model=list[OficinaOut])
async def oficinas(alcance: AlcanceDep, session: SessionDep) -> list[OficinaOut]:
    if not alcance.gestiona:
        raise HTTPException(403, "Solo Mesa de Entradas puede administrar las oficinas.")
    return [_oficina(o) for o in await servicio.listar_oficinas(session)]


@config_router.post("/oficinas", response_model=OficinaOut, status_code=201)
async def crear_oficina(cuerpo: OficinaIn, alcance: AlcanceDep, session: SessionDep) -> OficinaOut:
    try:
        return _oficina(
            await servicio.crear_oficina(
                session, alcance, cuerpo.codigo, cuerpo.nombre, cuerpo.letra
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@config_router.put("/oficinas/{codigo}", response_model=OficinaOut)
async def actualizar_oficina(
    codigo: str, cuerpo: OficinaCambio, alcance: AlcanceDep, session: SessionDep
) -> OficinaOut:
    try:
        return _oficina(
            await servicio.actualizar_oficina(
                session, alcance, codigo, cuerpo.nombre, cuerpo.activa, cuerpo.letra
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class IntegranteOut(BaseModel):
    id: uuid.UUID
    oficina_codigo: str
    email: str
    nombre: str
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


def _integrante(f: IntegranteModel) -> IntegranteOut:
    return IntegranteOut(
        id=f.id,
        oficina_codigo=f.oficina_codigo,
        email=f.email,
        nombre=f.nombre,
        activo=f.activo,
        actualizado_en=f.actualizado_en,
        actualizado_por=f.actualizado_por,
    )


class IntegranteIn(BaseModel):
    oficina_codigo: str = Field(max_length=12)
    email: str = Field(max_length=300)
    nombre: str = Field(max_length=300)


class IntegranteCambio(BaseModel):
    nombre: str = Field(max_length=300)
    activo: bool


@config_router.get("/integrantes", response_model=list[IntegranteOut])
async def integrantes(alcance: AlcanceDep, session: SessionDep) -> list[IntegranteOut]:
    try:
        return [_integrante(f) for f in await servicio.listar_integrantes(session, alcance)]
    except ERRORES as exc:
        raise _error(exc) from exc


@config_router.post("/integrantes", response_model=IntegranteOut, status_code=201)
async def agregar_integrante(
    cuerpo: IntegranteIn, alcance: AlcanceDep, session: SessionDep
) -> IntegranteOut:
    try:
        return _integrante(
            await servicio.agregar_integrante(
                session, alcance, cuerpo.oficina_codigo, cuerpo.email, cuerpo.nombre
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@config_router.put("/integrantes/{id_integrante}", response_model=IntegranteOut)
async def actualizar_integrante(
    id_integrante: uuid.UUID, cuerpo: IntegranteCambio, alcance: AlcanceDep, session: SessionDep
) -> IntegranteOut:
    try:
        return _integrante(
            await servicio.actualizar_integrante(
                session, alcance, id_integrante, cuerpo.nombre, cuerpo.activo
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class ClaveFirmaOut(BaseModel):
    actor_id: str
    nombre: str
    email: str
    bloqueada_hasta: datetime | None
    actualizado_en: datetime


@config_router.get("/claves-firma", response_model=list[ClaveFirmaOut])
async def claves_firma(alcance: AlcanceDep, session: SessionDep) -> list[ClaveFirmaOut]:
    try:
        filas = await servicio.listar_claves_firma(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        ClaveFirmaOut(
            actor_id=f.actor_id,
            nombre=f.nombre,
            email=f.email,
            bloqueada_hasta=f.bloqueada_hasta,
            actualizado_en=f.actualizado_en,
        )
        for f in filas
    ]


@config_router.delete("/claves-firma/{actor_id}", status_code=204)
async def blanquear_clave(actor_id: str, alcance: AlcanceDep, session: SessionDep) -> Response:
    try:
        await servicio.blanquear_clave_firma(session, alcance, actor_id[:80])
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


class FirmaObligatoriaIn(BaseModel):
    obligatoria: bool


@config_router.put("/firma-obligatoria", response_model=FirmaOut)
async def firma_obligatoria(
    cuerpo: FirmaObligatoriaIn, alcance: AlcanceDep, session: SessionDep
) -> FirmaOut:
    try:
        await servicio.fijar_firma_obligatoria(session, alcance, cuerpo.obligatoria)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _firma_out(session, alcance)
