"""API de la autorización del gasto: preventiva, factibilidad, intervención, dictamen y decreto.

Los permisos se controlan en `servicio`; acá solo se traducen sus errores. Los importes viajan
como texto decimal (nunca float).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.contabilidad.domain.clasificadores import formatear_codigo_partida
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.gasto.application import servicio
from municipal.modules.gasto.application.servicio import NoExiste, Repetido, SinPermisoGasto
from municipal.modules.gasto.domain.reglas import (
    ETIQUETA_PASO,
    ETIQUETA_RESULTADO,
    GastoInvalido,
    ResultadoIntervencion,
)
from municipal.modules.gasto.infrastructure.models import PreventivaModel
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.domain.tiempo import hoy_local
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/gasto", tags=["gasto"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ERRORES = (NoExiste, SinPermisoGasto, GastoInvalido, Repetido)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoGasto):
        return HTTPException(403, str(exc))
    if isinstance(exc, Repetido):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


def _anio_actual() -> int:
    return hoy_local(get_settings().municipio_timezone).year


# --- Acceso y configuración --------------------------------------------------------------------


class AccesoOut(BaseModel):
    participa: bool
    anio: int
    oficina_contaduria: str
    oficina_hacienda: str
    oficina_auditoria: str
    oficina_legal: str
    oficina_intendencia: str
    es_contaduria: bool
    es_auditoria: bool
    configura: bool


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await servicio.acceso(session, alcance)
    c = a.config
    return AccesoOut(
        participa=alcance.participa,
        anio=_anio_actual(),
        oficina_contaduria=c.oficina_contaduria,
        oficina_hacienda=c.oficina_hacienda,
        oficina_auditoria=c.oficina_auditoria,
        oficina_legal=c.oficina_legal,
        oficina_intendencia=c.oficina_intendencia,
        es_contaduria=a.es_contaduria,
        es_auditoria=a.es_auditoria,
        configura=a.configura,
    )


class ConfiguracionIn(BaseModel):
    oficina_contaduria: str = Field(max_length=12)
    oficina_hacienda: str = Field(max_length=12)
    oficina_auditoria: str = Field(max_length=12)
    oficina_legal: str = Field(max_length=12)
    oficina_intendencia: str = Field(max_length=12)


@router.put("/configuracion", response_model=AccesoOut)
async def configurar(
    cuerpo: ConfiguracionIn, alcance: AlcanceDep, session: SessionDep
) -> AccesoOut:
    try:
        await servicio.actualizar_configuracion(session, alcance, cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return await acceso(alcance, session)


class FormaOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activa: bool


class FormaIn(BaseModel):
    nombre: str = Field(max_length=240)
    activa: bool = True


@router.get("/formas", response_model=list[FormaOut])
async def formas(_actor: ActorDep, session: SessionDep, activas: bool = False) -> list[FormaOut]:
    return [
        FormaOut(id=f.id, nombre=f.nombre, activa=f.activa)
        for f in await servicio.listar_formas(session, solo_activas=activas)
    ]


@router.post("/formas", response_model=FormaOut, status_code=201)
async def crear_forma(cuerpo: FormaIn, alcance: AlcanceDep, session: SessionDep) -> FormaOut:
    try:
        f = await servicio.crear_forma(session, alcance, nombre=cuerpo.nombre)
    except ERRORES as exc:
        raise _error(exc) from exc
    return FormaOut(id=f.id, nombre=f.nombre, activa=f.activa)


@router.put("/formas/{id_forma}", response_model=FormaOut)
async def actualizar_forma(
    id_forma: uuid.UUID, cuerpo: FormaIn, alcance: AlcanceDep, session: SessionDep
) -> FormaOut:
    try:
        f = await servicio.actualizar_forma(
            session, alcance, id_forma, nombre=cuerpo.nombre, activa=cuerpo.activa
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return FormaOut(id=f.id, nombre=f.nombre, activa=f.activa)


class NumeracionOut(BaseModel):
    anio: int
    preventiva: int  # próximo número
    intervencion: int


class NumeracionIn(BaseModel):
    tipo: str = Field(max_length=20)
    anio: int
    proximo: int


@router.get("/numeracion", response_model=NumeracionOut)
async def numeracion(
    _actor: ActorDep, session: SessionDep, anio: int | None = None
) -> NumeracionOut:
    a = anio or _anio_actual()
    return NumeracionOut(
        anio=a,
        preventiva=await servicio.proximo_numero(session, "preventiva", a),
        intervencion=await servicio.proximo_numero(session, "intervencion", a),
    )


@router.put("/numeracion", response_model=NumeracionOut)
async def fijar_numeracion(
    cuerpo: NumeracionIn, alcance: AlcanceDep, session: SessionDep
) -> NumeracionOut:
    try:
        await servicio.fijar_proximo_numero(
            session, alcance, tipo=cuerpo.tipo, anio=cuerpo.anio, proximo=cuerpo.proximo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await numeracion(alcance.actor, session, cuerpo.anio)


# --- Saldos ------------------------------------------------------------------------------------


class SaldoOut(BaseModel):
    partida: str
    partida_formateada: str
    descripcion: str
    credito_vigente: Decimal
    afectado_previo: Decimal
    preventivas: Decimal
    saldo: Decimal


def _saldo(s: servicio.SaldoPartida) -> SaldoOut:
    return SaldoOut(
        partida=s.partida.codigo,
        partida_formateada=formatear_codigo_partida(s.partida.codigo),
        descripcion=s.partida.descripcion,
        credito_vigente=s.credito_vigente,
        afectado_previo=s.afectado_previo,
        preventivas=s.preventivas,
        saldo=s.saldo,
    )


@router.get("/saldos", response_model=list[SaldoOut])
async def saldos(
    alcance: AlcanceDep, session: SessionDep, anio: int | None = None
) -> list[SaldoOut]:
    try:
        filas = await servicio.saldos(session, alcance, anio=anio or _anio_actual())
    except ERRORES as exc:
        raise _error(exc) from exc
    return [_saldo(s) for s in filas]


class AfectadoIn(BaseModel):
    anio: int
    importe: str = Field(max_length=40)


@router.put("/saldos/{partida}/afectado", response_model=SaldoOut)
async def fijar_afectado(
    partida: str, cuerpo: AfectadoIn, alcance: AlcanceDep, session: SessionDep
) -> SaldoOut:
    try:
        s = await servicio.fijar_afectado_previo(
            session, alcance, partida=partida[:11], anio=cuerpo.anio, importe=cuerpo.importe
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _saldo(s)


# --- Estado del pedido -------------------------------------------------------------------------


class LineaOut(BaseModel):
    partida: str
    partida_formateada: str
    descripcion: str
    saldo_previo: Decimal
    importe: Decimal


class PreventivaOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    forma_contratacion: str
    importe: Decimal
    creada_por: str
    factibilidad_por: str | None
    factibilidad_en: datetime | None
    anulada: bool
    motivo_anulacion: str
    anulada_por: str | None
    lineas: list[LineaOut]


class IntervencionOut(BaseModel):
    numero: int
    anio: int
    fecha: date
    resultado: str
    resultado_etiqueta: str
    observaciones: str
    creada_por: str


class DictamenOut(BaseModel):
    fecha: date
    conforme: bool
    texto: str
    creado_por: str


class DecretoOut(BaseModel):
    numero: int
    anio: int
    fecha: date
    texto: str
    creado_por: str


class ProveedorOut(BaseModel):
    nombre: str
    total: Decimal


class AccionesOut(BaseModel):
    preventiva: bool
    anular: bool
    factibilidad: bool
    intervencion: bool
    dictamen: bool
    decreto: bool


class EstadoOut(BaseModel):
    pedido_id: uuid.UUID
    pedido: str
    expediente_id: uuid.UUID
    expediente: str
    asunto: str
    oficina_solicitante: str
    adjudicado: bool
    total_adjudicado: Decimal
    proveedores: list[ProveedorOut]
    paso: str
    paso_etiqueta: str
    preventiva: PreventivaOut | None
    anuladas: list[PreventivaOut]
    intervenciones: list[IntervencionOut]
    dictamenes: list[DictamenOut]
    decreto: DecretoOut | None
    acciones: AccionesOut


def _preventiva(p: PreventivaModel, lineas: list[LineaOut]) -> PreventivaOut:
    return PreventivaOut(
        id=p.id,
        numero=p.numero,
        anio=p.anio,
        fecha=p.fecha,
        forma_contratacion=p.forma_contratacion,
        importe=p.importe,
        creada_por=p.creada_por,
        factibilidad_por=p.factibilidad_por,
        factibilidad_en=p.factibilidad_en,
        anulada=p.anulada,
        motivo_anulacion=p.motivo_anulacion,
        anulada_por=p.anulada_por,
        lineas=lineas,
    )


@router.get("/pedidos/{id_pedido}", response_model=EstadoOut)
async def estado(id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> EstadoOut:
    try:
        e = await servicio.estado(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc
    exp = e.expediente
    return EstadoOut(
        pedido_id=e.pedido.id,
        pedido=f"{e.pedido.numero}/{e.pedido.anio}",
        expediente_id=exp.id,
        expediente=identificacion(exp.numero, exp.letra, exp.anio),
        asunto=exp.asunto,
        oficina_solicitante=e.pedido.oficina_solicitante,
        adjudicado=e.pedido.estado == "adjudicado",
        total_adjudicado=e.adjudicacion.total,
        proveedores=[
            ProveedorOut(nombre=t.nombre, total=t.total) for t in e.adjudicacion.por_proveedor
        ],
        paso=e.paso.value,
        paso_etiqueta=ETIQUETA_PASO[e.paso],
        preventiva=_preventiva(
            e.preventiva,
            [
                LineaOut(
                    partida=linea.partida_codigo,
                    partida_formateada=formatear_codigo_partida(linea.partida_codigo),
                    descripcion=partida.descripcion,
                    saldo_previo=linea.saldo_previo,
                    importe=linea.importe,
                )
                for linea, partida in e.lineas
            ],
        )
        if e.preventiva
        else None,
        anuladas=[_preventiva(p, []) for p in e.anuladas],
        intervenciones=[
            IntervencionOut(
                numero=i.numero,
                anio=i.anio,
                fecha=i.fecha,
                resultado=i.resultado,
                resultado_etiqueta=ETIQUETA_RESULTADO[ResultadoIntervencion(i.resultado)],
                observaciones=i.observaciones,
                creada_por=i.creada_por,
            )
            for i in e.intervenciones
        ],
        dictamenes=[
            DictamenOut(fecha=d.fecha, conforme=d.conforme, texto=d.texto, creado_por=d.creado_por)
            for d in e.dictamenes
        ],
        decreto=DecretoOut(
            numero=e.decreto.numero,
            anio=e.decreto.anio,
            fecha=e.decreto.fecha,
            texto=e.decreto.texto,
            creado_por=e.decreto.creado_por,
        )
        if e.decreto
        else None,
        acciones=AccionesOut(**{k: getattr(e.acciones, k) for k in AccionesOut.model_fields}),
    )


class LineaIn(BaseModel):
    partida: str = Field(max_length=11)
    importe: str = Field(max_length=40)


class PreventivaIn(BaseModel):
    forma_id: uuid.UUID
    lineas: list[LineaIn] = Field(max_length=40)
    fojas: int


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)


class FojasIn(BaseModel):
    fojas: int = 0


class IntervencionIn(BaseModel):
    resultado: str = Field(max_length=30)
    observaciones: str = Field(default="", max_length=8000)
    fojas: int


class DictamenIn(BaseModel):
    conforme: bool
    texto: str = Field(max_length=8000)
    fojas: int


class DecretoIn(BaseModel):
    numero: int
    fecha: date
    fojas: int


@router.post("/pedidos/{id_pedido}/preventiva", response_model=EstadoOut)
async def emitir_preventiva(
    id_pedido: uuid.UUID, cuerpo: PreventivaIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.emitir_preventiva(
            session,
            alcance,
            id_pedido,
            id_forma=cuerpo.forma_id,
            lineas=[(linea.partida, linea.importe) for linea in cuerpo.lineas],
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/anular", response_model=EstadoOut)
async def anular(
    id_pedido: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.anular_preventiva(session, alcance, id_pedido, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/factibilidad", response_model=EstadoOut)
async def factibilidad(
    id_pedido: uuid.UUID, cuerpo: FojasIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.dar_factibilidad(session, alcance, id_pedido, fojas=cuerpo.fojas)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/intervencion", response_model=EstadoOut)
async def intervencion(
    id_pedido: uuid.UUID, cuerpo: IntervencionIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.intervenir(
            session,
            alcance,
            id_pedido,
            resultado=cuerpo.resultado,
            observaciones=cuerpo.observaciones,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/dictamen", response_model=EstadoOut)
async def dictamen(
    id_pedido: uuid.UUID, cuerpo: DictamenIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.dictaminar(
            session,
            alcance,
            id_pedido,
            conforme=cuerpo.conforme,
            texto_dictamen=cuerpo.texto,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/decreto", response_model=EstadoOut)
async def decreto(
    id_pedido: uuid.UUID, cuerpo: DecretoIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.registrar_decreto(
            session,
            alcance,
            id_pedido,
            numero=cuerpo.numero,
            fecha=cuerpo.fecha,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


# --- Listado -----------------------------------------------------------------------------------


class FilaOut(BaseModel):
    pedido_id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    expediente: str
    asunto: str
    importe: Decimal
    anulada: bool
    paso: str
    paso_etiqueta: str


@router.get("/preventivas", response_model=list[FilaOut])
async def preventivas(
    alcance: AlcanceDep, session: SessionDep, anio: Annotated[int | None, Query()] = None
) -> list[FilaOut]:
    try:
        filas = await servicio.listar_preventivas(session, alcance, anio=anio or _anio_actual())
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        FilaOut(
            pedido_id=f.preventiva.pedido_id,
            numero=f.preventiva.numero,
            anio=f.preventiva.anio,
            fecha=f.preventiva.fecha,
            expediente=identificacion(f.expediente.numero, f.expediente.letra, f.expediente.anio),
            asunto=f.expediente.asunto,
            importe=f.preventiva.importe,
            anulada=f.preventiva.anulada,
            paso=f.paso.value,
            paso_etiqueta="Anulada" if f.preventiva.anulada else ETIQUETA_PASO[f.paso],
        )
        for f in filas
    ]
