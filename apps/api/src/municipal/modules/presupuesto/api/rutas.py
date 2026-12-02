"""API de preparación del presupuesto.

Hacienda (rol ``presupuesto``) ve y decide sobre todos los sectores. Un responsable de sector
(habilitado por Hacienda en la aplicación, por su correo) ve y carga solo su sector. Los permisos
se controlan acá y en la capa de aplicación; la interfaz solo los refleja.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.contabilidad.domain.clasificadores import formatear_codigo_partida
from municipal.modules.contabilidad.infrastructure.models import SectorModel
from municipal.modules.identidad.api.deps import ActorDep
from municipal.modules.presupuesto.application import configuracion, necesidades, proyeccion
from municipal.modules.presupuesto.application.comun import (
    Alcance,
    NoExiste,
    Repetido,
    SinPermiso,
    alcance_de,
    partidas_habilitadas,
)
from municipal.modules.presupuesto.domain.reglas import (
    ETIQUETA_CATEGORIA,
    ETIQUETA_EJERCICIO,
    ETIQUETA_METODO,
    ETIQUETA_NECESIDAD,
    ETIQUETA_PRIORIDAD,
    Categoria,
    EstadoEjercicio,
    EstadoNecesidad,
    Metodo,
    PresupuestoInvalido,
    Prioridad,
)
from municipal.modules.presupuesto.infrastructure.models import (
    CatalogoModel,
    EjercicioModel,
    NecesidadModel,
    ResponsableModel,
)
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/presupuesto", tags=["presupuesto"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SIN_ACCESO = (
    "No participás de la preparación del presupuesto. Pedile a Hacienda que te habilite como "
    "responsable de tu sector."
)


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await alcance_de(session, actor)


async def _participante(alcance: Annotated[Alcance, Depends(_alcance)]) -> Alcance:
    if not alcance.participa:
        raise HTTPException(403, SIN_ACCESO)
    return alcance


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ParticipanteDep = Annotated[Alcance, Depends(_participante)]


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermiso):
        return HTTPException(403, str(exc))
    if isinstance(exc, Repetido):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


ERRORES = (NoExiste, SinPermiso, PresupuestoInvalido)


# --- Acceso y ejercicios --------------------------------------------------------------------


class SectorBreve(BaseModel):
    codigo: str
    nombre: str


class EjercicioOut(BaseModel):
    anio: int
    estado: str
    estado_etiqueta: str
    pauta_porcentaje: Decimal
    version: int
    actualizado_en: datetime
    actualizado_por: str


def _ejercicio(f: EjercicioModel) -> EjercicioOut:
    return EjercicioOut(
        anio=f.anio,
        estado=f.estado,
        estado_etiqueta=ETIQUETA_EJERCICIO[EstadoEjercicio(f.estado)],
        pauta_porcentaje=f.pauta_porcentaje,
        version=f.version,
        actualizado_en=f.actualizado_en,
        actualizado_por=f.actualizado_por,
    )


class AccesoOut(BaseModel):
    hacienda: bool
    sectores: list[SectorBreve]
    ejercicios: list[EjercicioOut]


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    """Qué ve el usuario. Responde también a quien no participa, para explicarle por qué."""
    consulta = select(SectorModel).where(SectorModel.activo.is_(True)).order_by(SectorModel.nombre)
    if not alcance.hacienda:
        consulta = consulta.where(SectorModel.codigo.in_(alcance.sectores))
    sectores = [
        SectorBreve(codigo=s.codigo, nombre=s.nombre)
        for s in (await session.execute(consulta)).scalars()
    ]
    ejercicios = (
        [_ejercicio(e) for e in await configuracion.listar_ejercicios(session)]
        if alcance.participa
        else []
    )
    return AccesoOut(hacienda=alcance.hacienda, sectores=sectores, ejercicios=ejercicios)


class EjercicioNuevo(BaseModel):
    anio: int
    pauta_porcentaje: Decimal = Field(max_digits=9, decimal_places=2)


class PautaCambio(BaseModel):
    pauta_porcentaje: Decimal = Field(max_digits=9, decimal_places=2)


@router.post("/ejercicios", response_model=EjercicioOut, status_code=201)
async def crear_ejercicio(
    cuerpo: EjercicioNuevo, alcance: ParticipanteDep, session: SessionDep
) -> EjercicioOut:
    try:
        return _ejercicio(
            await configuracion.crear_ejercicio(
                session, alcance, cuerpo.anio, cuerpo.pauta_porcentaje
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/ejercicios/{anio}", response_model=EjercicioOut)
async def cambiar_pauta(
    anio: int, cuerpo: PautaCambio, alcance: ParticipanteDep, session: SessionDep
) -> EjercicioOut:
    try:
        return _ejercicio(
            await configuracion.cambiar_pauta(session, alcance, anio, cuerpo.pauta_porcentaje)
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class Motivo(BaseModel):
    motivo: str = Field(default="", max_length=2000)


@router.post("/ejercicios/{anio}/cerrar", response_model=EjercicioOut)
async def cerrar(anio: int, alcance: ParticipanteDep, session: SessionDep) -> EjercicioOut:
    try:
        return _ejercicio(await proyeccion.cerrar(session, alcance, anio))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/ejercicios/{anio}/reabrir", response_model=EjercicioOut)
async def reabrir(
    anio: int, cuerpo: Motivo, alcance: ParticipanteDep, session: SessionDep
) -> EjercicioOut:
    try:
        return _ejercicio(await proyeccion.reabrir(session, alcance, anio, cuerpo.motivo))
    except ERRORES as exc:
        raise _error(exc) from exc


class CierreOut(BaseModel):
    accion: str
    version: int
    total: Decimal
    motivo: str
    ocurrido_en: datetime
    actor_nombre: str


@router.get("/ejercicios/{anio}/historial", response_model=list[CierreOut])
async def historial(anio: int, alcance: ParticipanteDep, session: SessionDep) -> list[CierreOut]:
    try:
        filas = await proyeccion.historial(session, alcance, anio)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        CierreOut(
            accion=f.accion,
            version=f.version,
            total=f.total,
            motivo=str(f.consolidado.get("motivo", "")) if f.accion == "reabrir" else "",
            ocurrido_en=f.ocurrido_en,
            actor_nombre=f.actor_nombre,
        )
        for f in filas
    ]


# --- Configuración: responsables, catálogos, compartidas ------------------------------------


class ResponsableOut(BaseModel):
    id: uuid.UUID
    email: str
    nombre: str
    sector_codigo: str
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


class ResponsableNuevo(BaseModel):
    email: str = Field(max_length=300)
    nombre: str = Field(max_length=300)
    sector_codigo: str = Field(max_length=20)


class ResponsableCambio(BaseModel):
    nombre: str = Field(max_length=300)
    sector_codigo: str = Field(max_length=20)
    activo: bool


def _responsable(f: ResponsableModel) -> ResponsableOut:
    return ResponsableOut.model_validate(f, from_attributes=True)


@router.get("/responsables", response_model=list[ResponsableOut])
async def listar_responsables(
    alcance: ParticipanteDep, session: SessionDep
) -> list[ResponsableOut]:
    try:
        return [_responsable(f) for f in await configuracion.listar_responsables(session, alcance)]
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/responsables", response_model=ResponsableOut, status_code=201)
async def crear_responsable(
    cuerpo: ResponsableNuevo, alcance: ParticipanteDep, session: SessionDep
) -> ResponsableOut:
    try:
        return _responsable(
            await configuracion.crear_responsable(
                session, alcance, cuerpo.email, cuerpo.nombre, cuerpo.sector_codigo
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/responsables/{id_responsable}", response_model=ResponsableOut)
async def modificar_responsable(
    id_responsable: uuid.UUID,
    cuerpo: ResponsableCambio,
    alcance: ParticipanteDep,
    session: SessionDep,
) -> ResponsableOut:
    try:
        return _responsable(
            await configuracion.modificar_responsable(
                session, alcance, id_responsable, cuerpo.nombre, cuerpo.sector_codigo, cuerpo.activo
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class ItemOut(BaseModel):
    id: uuid.UUID
    categoria: str
    valor: str
    tipo_padre: str | None
    multiplicador: Decimal | None
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


class CatalogoOut(BaseModel):
    categorias: dict[str, str]
    items: list[ItemOut]


class ItemNuevo(BaseModel):
    categoria: Categoria
    valor: str = Field(max_length=300)
    tipo_padre: str | None = Field(default=None, max_length=300)
    multiplicador: Decimal | None = Field(default=None, max_digits=8, decimal_places=2)


class ItemCambio(BaseModel):
    valor: str = Field(max_length=300)
    tipo_padre: str | None = Field(default=None, max_length=300)
    multiplicador: Decimal | None = Field(default=None, max_digits=8, decimal_places=2)
    activo: bool


def _item(f: CatalogoModel) -> ItemOut:
    return ItemOut.model_validate(f, from_attributes=True)


@router.get("/catalogos", response_model=CatalogoOut)
async def catalogos(alcance: ParticipanteDep, session: SessionDep) -> CatalogoOut:
    filas = await configuracion.listar_catalogo(session)
    if not alcance.hacienda:
        filas = [f for f in filas if f.activo]
    return CatalogoOut(
        categorias={c.value: e for c, e in ETIQUETA_CATEGORIA.items()},
        items=[_item(f) for f in filas],
    )


@router.post("/catalogos", response_model=ItemOut, status_code=201)
async def crear_item(cuerpo: ItemNuevo, alcance: ParticipanteDep, session: SessionDep) -> ItemOut:
    try:
        return _item(
            await configuracion.crear_item(
                session,
                alcance,
                cuerpo.categoria,
                cuerpo.valor,
                cuerpo.tipo_padre,
                cuerpo.multiplicador,
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/catalogos/{id_item}", response_model=ItemOut)
async def modificar_item(
    id_item: uuid.UUID, cuerpo: ItemCambio, alcance: ParticipanteDep, session: SessionDep
) -> ItemOut:
    try:
        return _item(
            await configuracion.modificar_item(
                session,
                alcance,
                id_item,
                cuerpo.valor,
                cuerpo.tipo_padre,
                cuerpo.multiplicador,
                cuerpo.activo,
            )
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class CompartidaOut(BaseModel):
    codigo: str
    codigo_formateado: str
    descripcion: str
    sectores: list[str]


class SectoresCambio(BaseModel):
    sectores: list[str] = Field(max_length=100)


@router.get("/compartidas", response_model=list[CompartidaOut])
async def compartidas(alcance: ParticipanteDep, session: SessionDep) -> list[CompartidaOut]:
    return [
        CompartidaOut(
            codigo=p.codigo,
            codigo_formateado=formatear_codigo_partida(p.codigo),
            descripcion=p.descripcion,
            sectores=s,
        )
        for p, s in await configuracion.listar_compartidas(session)
    ]


@router.put("/compartidas/{codigo}", response_model=list[str])
async def cambiar_compartida(
    codigo: str, cuerpo: SectoresCambio, alcance: ParticipanteDep, session: SessionDep
) -> list[str]:
    try:
        return await configuracion.cambiar_sectores_compartida(
            session, alcance, codigo, cuerpo.sectores
        )
    except ERRORES as exc:
        raise _error(exc) from exc


class PartidaBreve(BaseModel):
    codigo: str
    codigo_formateado: str
    descripcion: str
    asignacion: str


@router.get("/partidas-habilitadas", response_model=list[PartidaBreve])
async def habilitadas(
    sector: str, alcance: ParticipanteDep, session: SessionDep
) -> list[PartidaBreve]:
    if not alcance.ve_sector(sector):
        raise HTTPException(403, "No tenés acceso a ese sector.")
    return [
        PartidaBreve(
            codigo=p.codigo,
            codigo_formateado=formatear_codigo_partida(p.codigo),
            descripcion=p.descripcion,
            asignacion=p.asignacion or "",
        )
        for p in await partidas_habilitadas(session, sector)
    ]


# --- Necesidades ----------------------------------------------------------------------------


class NecesidadIn(BaseModel):
    sector_codigo: str = Field(max_length=20)
    dependencia: str = Field(default="", max_length=300)
    programa: str = Field(default="", max_length=300)
    tipo: str = Field(max_length=200)
    rubro: str = Field(max_length=200)
    descripcion: str = Field(max_length=5000)
    fundamentacion: str = Field(default="", max_length=5000)
    unidad: str = Field(max_length=200)
    cantidad: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    frecuencia: str = Field(max_length=200)
    prioridad: Prioridad
    costo_unitario: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    costo_total_manual: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    motivo_costo_manual: str = Field(default="", max_length=5000)
    fuente_costo: str = Field(default="", max_length=300)
    ubicacion: str = Field(default="", max_length=300)
    observaciones: str = Field(default="", max_length=5000)

    def datos(self) -> necesidades.DatosNecesidad:
        return necesidades.DatosNecesidad(
            sector=self.sector_codigo,
            dependencia=self.dependencia,
            programa=self.programa,
            tipo=self.tipo,
            rubro=self.rubro,
            descripcion=self.descripcion,
            fundamentacion=self.fundamentacion,
            unidad=self.unidad,
            cantidad=self.cantidad,
            frecuencia=self.frecuencia,
            prioridad=self.prioridad.value,
            costo_unitario=self.costo_unitario,
            costo_total_manual=self.costo_total_manual,
            motivo_costo_manual=self.motivo_costo_manual,
            fuente_costo=self.fuente_costo,
            ubicacion=self.ubicacion,
            observaciones=self.observaciones,
        )


class NecesidadOut(BaseModel):
    id: uuid.UUID
    anio: int
    sector_codigo: str
    dependencia: str
    programa: str
    tipo: str
    rubro: str
    descripcion: str
    fundamentacion: str
    unidad: str
    cantidad: Decimal
    frecuencia: str
    multiplicador: Decimal
    cantidad_anual: Decimal
    prioridad: str
    prioridad_etiqueta: str
    costo_unitario: Decimal
    costo_total: Decimal
    costo_total_manual: bool
    motivo_costo_manual: str
    fuente_costo: str
    ubicacion: str
    observaciones: str
    partida_codigo: str | None
    partida_formateada: str | None
    estado: str
    estado_etiqueta: str
    observacion_hacienda: str
    editable: bool
    creado_en: datetime
    creado_por: str
    actualizado_en: datetime
    actualizado_por: str


def _necesidad(f: NecesidadModel, alcance: Alcance) -> NecesidadOut:
    datos: dict[str, Any] = {
        c: getattr(f, c) for c in NecesidadOut.model_fields if hasattr(NecesidadModel, c)
    }
    return NecesidadOut(
        **datos,
        prioridad_etiqueta=ETIQUETA_PRIORIDAD[Prioridad(f.prioridad)],
        partida_formateada=formatear_codigo_partida(f.partida_codigo) if f.partida_codigo else None,
        estado_etiqueta=ETIQUETA_NECESIDAD[EstadoNecesidad(f.estado)],
        editable=necesidades.puede_editar(alcance, f),
    )


class Revision(BaseModel):
    observacion: str = Field(default="", max_length=2000)


class Aprobacion(Revision):
    partida_codigo: str = Field(max_length=30)


@router.get("/ejercicios/{anio}/necesidades", response_model=list[NecesidadOut])
async def listar_necesidades(
    anio: int,
    alcance: ParticipanteDep,
    session: SessionDep,
    sector: Annotated[str, Query(max_length=20)] = "",
    estado: Annotated[str, Query(max_length=12)] = "",
) -> list[NecesidadOut]:
    try:
        filas = await necesidades.listar(session, alcance, anio, sector or None, estado or None)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [_necesidad(f, alcance) for f in filas]


@router.post("/ejercicios/{anio}/necesidades", response_model=NecesidadOut, status_code=201)
async def crear_necesidad(
    anio: int, cuerpo: NecesidadIn, alcance: ParticipanteDep, session: SessionDep
) -> NecesidadOut:
    try:
        return _necesidad(await necesidades.crear(session, alcance, anio, cuerpo.datos()), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/necesidades/{id_necesidad}", response_model=NecesidadOut)
async def modificar_necesidad(
    id_necesidad: uuid.UUID, cuerpo: NecesidadIn, alcance: ParticipanteDep, session: SessionDep
) -> NecesidadOut:
    try:
        return _necesidad(
            await necesidades.modificar(session, alcance, id_necesidad, cuerpo.datos()), alcance
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/necesidades/{id_necesidad}/enviar", response_model=NecesidadOut)
async def enviar_necesidad(
    id_necesidad: uuid.UUID, alcance: ParticipanteDep, session: SessionDep
) -> NecesidadOut:
    try:
        return _necesidad(await necesidades.enviar(session, alcance, id_necesidad), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/necesidades/{id_necesidad}/anular", response_model=NecesidadOut)
async def anular_necesidad(
    id_necesidad: uuid.UUID, alcance: ParticipanteDep, session: SessionDep
) -> NecesidadOut:
    try:
        return _necesidad(await necesidades.anular(session, alcance, id_necesidad), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/necesidades/{id_necesidad}/aprobar", response_model=NecesidadOut)
async def aprobar_necesidad(
    id_necesidad: uuid.UUID, cuerpo: Aprobacion, alcance: ParticipanteDep, session: SessionDep
) -> NecesidadOut:
    try:
        return _necesidad(
            await necesidades.aprobar(
                session, alcance, id_necesidad, cuerpo.partida_codigo, cuerpo.observacion
            ),
            alcance,
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/necesidades/{id_necesidad}/devolver", response_model=NecesidadOut)
async def devolver_necesidad(
    id_necesidad: uuid.UUID, cuerpo: Revision, alcance: ParticipanteDep, session: SessionDep
) -> NecesidadOut:
    try:
        return _necesidad(
            await necesidades.devolver(session, alcance, id_necesidad, cuerpo.observacion),
            alcance,
        )
    except ERRORES as exc:
        raise _error(exc) from exc


# --- Proyección y consolidado ---------------------------------------------------------------


class LineaOut(BaseModel):
    partida_codigo: str
    codigo_formateado: str
    descripcion: str
    asignacion: str
    objeto_prefijo: str | None
    base_anterior: Decimal
    base_previa: Decimal
    sugerido: Decimal
    metodo: str
    metodo_etiqueta: str
    monto_base: Decimal
    justificacion: str
    necesidades: Decimal
    cantidad_necesidades: int
    total: Decimal
    variacion: Decimal | None
    guardada: bool
    actualizado_en: str | None
    actualizado_por: str | None


class ProyeccionOut(BaseModel):
    anio: int
    pauta: Decimal
    sector_codigo: str
    sector_nombre: str
    estado: str
    estado_etiqueta: str
    observacion_hacienda: str
    editable: bool
    puede_enviar: bool
    puede_revisar: bool
    lineas: list[LineaOut]
    total: Decimal
    total_necesidades: Decimal
    base_directas: Decimal
    total_directas: Decimal
    variacion_directas: Decimal | None
    lineas_propias: int


def _proyeccion(v: proyeccion.VistaSector, alcance: Alcance) -> ProyeccionOut:
    datos = asdict(v)
    datos["lineas"] = [
        LineaOut(**x, metodo_etiqueta=ETIQUETA_METODO[Metodo(x["metodo"])]) for x in datos["lineas"]
    ]
    return ProyeccionOut(
        **datos,
        puede_enviar=v.editable and v.estado in {"sin_carga", "borrador", "devuelta"},
        puede_revisar=alcance.hacienda and v.estado == "enviada",
    )


class LineaIn(BaseModel):
    metodo: Metodo
    monto_base: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    justificacion: str = Field(default="", max_length=3000)


@router.get("/ejercicios/{anio}/proyeccion/{sector}", response_model=ProyeccionOut)
async def ver_proyeccion(
    anio: int, sector: str, alcance: ParticipanteDep, session: SessionDep
) -> ProyeccionOut:
    try:
        return _proyeccion(await proyeccion.vista_sector(session, alcance, anio, sector), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/ejercicios/{anio}/proyeccion/{sector}/{partida}", response_model=ProyeccionOut)
async def guardar_linea(
    anio: int,
    sector: str,
    partida: str,
    cuerpo: LineaIn,
    alcance: ParticipanteDep,
    session: SessionDep,
) -> ProyeccionOut:
    try:
        await proyeccion.guardar_linea(
            session,
            alcance,
            anio,
            sector,
            partida,
            cuerpo.metodo.value,
            cuerpo.monto_base,
            cuerpo.justificacion,
        )
        return _proyeccion(await proyeccion.vista_sector(session, alcance, anio, sector), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/ejercicios/{anio}/proyeccion/{sector}/enviar", response_model=ProyeccionOut)
async def enviar_proyeccion(
    anio: int, sector: str, alcance: ParticipanteDep, session: SessionDep
) -> ProyeccionOut:
    try:
        await proyeccion.enviar(session, alcance, anio, sector)
        return _proyeccion(await proyeccion.vista_sector(session, alcance, anio, sector), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/ejercicios/{anio}/proyeccion/{sector}/aprobar", response_model=ProyeccionOut)
async def aprobar_proyeccion(
    anio: int, sector: str, cuerpo: Revision, alcance: ParticipanteDep, session: SessionDep
) -> ProyeccionOut:
    try:
        await proyeccion.aprobar(session, alcance, anio, sector, cuerpo.observacion)
        return _proyeccion(await proyeccion.vista_sector(session, alcance, anio, sector), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/ejercicios/{anio}/proyeccion/{sector}/devolver", response_model=ProyeccionOut)
async def devolver_proyeccion(
    anio: int, sector: str, cuerpo: Revision, alcance: ParticipanteDep, session: SessionDep
) -> ProyeccionOut:
    try:
        await proyeccion.devolver(session, alcance, anio, sector, cuerpo.observacion)
        return _proyeccion(await proyeccion.vista_sector(session, alcance, anio, sector), alcance)
    except ERRORES as exc:
        raise _error(exc) from exc


class AperturaOut(BaseModel):
    codigo: str
    nombre: str
    total: Decimal


class PartidaConsolidadaOut(BaseModel):
    codigo: str
    codigo_formateado: str
    descripcion: str
    asignacion: str
    objeto_prefijo: str | None
    base_previa: Decimal
    base_anterior: Decimal
    proyectado: Decimal
    variacion: Decimal | None
    sectores: list[AperturaOut]


class SectorConsolidadoOut(BaseModel):
    codigo: str
    nombre: str
    estado: str
    estado_etiqueta: str
    observacion_hacienda: str
    base_directas: Decimal
    proyectado: Decimal
    necesidades_aprobadas: Decimal
    necesidades_pendientes: int
    variacion_directas: Decimal | None


class ObjetoConsolidadoOut(BaseModel):
    prefijo: str
    nombre: str
    base_anterior: Decimal
    proyectado: Decimal
    variacion: Decimal | None


class ConsolidadoOut(BaseModel):
    anio: int
    estado: str
    version: int
    pauta: Decimal
    total_previa: Decimal
    total_anterior: Decimal
    total_proyectado: Decimal
    variacion: Decimal | None
    partidas: list[PartidaConsolidadaOut]
    sectores: list[SectorConsolidadoOut]
    objetos: list[ObjetoConsolidadoOut]
    sin_sector: list[str]
    pendientes_revision: list[str]


@router.get("/ejercicios/{anio}/consolidado", response_model=ConsolidadoOut)
async def ver_consolidado(
    anio: int, alcance: ParticipanteDep, session: SessionDep
) -> ConsolidadoOut:
    try:
        return ConsolidadoOut.model_validate(
            asdict(await proyeccion.consolidado(session, alcance, anio))
        )
    except ERRORES as exc:
        raise _error(exc) from exc


@router.get("/ejercicios/{anio}/versiones/{version}", response_model=ConsolidadoOut)
async def ver_version(
    anio: int, version: int, alcance: ParticipanteDep, session: SessionDep
) -> ConsolidadoOut:
    """El anteproyecto tal como quedó al cerrar esa versión."""
    try:
        fila = await proyeccion.version_cerrada(session, alcance, anio, version)
    except ERRORES as exc:
        raise _error(exc) from exc
    return ConsolidadoOut.model_validate(fila.consolidado)
