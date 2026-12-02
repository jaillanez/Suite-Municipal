"""API de contabilidad: plan de cuentas y clasificadores presupuestarios.

Consultar requiere solo ingresar. Crear, modificar e importar requiere el rol ``contabilidad``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.contabilidad.application import clasificadores, plan_cuentas
from municipal.modules.contabilidad.domain.clasificadores import (
    ETIQUETA_ASIGNACION,
    ETIQUETA_TIPO,
    Asignacion,
    ClasificadorInvalido,
    DatosPartida,
    TipoPartida,
    formatear_codigo_partida,
    formatear_prefijo_objeto,
)
from municipal.modules.contabilidad.domain.plan_cuentas import CuentaInvalida
from municipal.modules.contabilidad.infrastructure.models import (
    CuentaModel,
    ObjetoGastoModel,
    PartidaModel,
    SectorModel,
)
from municipal.modules.identidad.api.deps import ActorDep, requiere
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/contabilidad", tags=["contabilidad"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
ContadorDep = Annotated[Actor, Depends(requiere(Permiso.ADMINISTRAR_CONTABILIDAD))]

MAXIMO_CSV = 2_000_000  # caracteres


def _error(exc: ValueError) -> HTTPException:
    repetido = isinstance(exc, clasificadores.Repetido | plan_cuentas.CuentaRepetida)
    return HTTPException(409 if repetido else 422, str(exc))


# --- Sectores -------------------------------------------------------------------------------


class SectorOut(BaseModel):
    codigo: str
    nombre: str
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


class SectorNuevo(BaseModel):
    codigo: str = Field(max_length=20)
    nombre: str = Field(max_length=250)


class SectorCambio(BaseModel):
    nombre: str = Field(max_length=250)
    activo: bool


def _sector(f: SectorModel) -> SectorOut:
    return SectorOut.model_validate(f, from_attributes=True)


@router.get("/sectores", response_model=list[SectorOut])
async def listar_sectores(_: ActorDep, session: SessionDep) -> list[SectorOut]:
    return [_sector(f) for f in await clasificadores.listar_sectores(session)]


@router.post("/sectores", response_model=SectorOut, status_code=201)
async def crear_sector(cuerpo: SectorNuevo, actor: ContadorDep, session: SessionDep) -> SectorOut:
    try:
        return _sector(
            await clasificadores.crear_sector(session, actor, cuerpo.codigo, cuerpo.nombre)
        )
    except ClasificadorInvalido as exc:
        raise _error(exc) from exc


@router.put("/sectores/{codigo}", response_model=SectorOut)
async def modificar_sector(
    codigo: str, cuerpo: SectorCambio, actor: ContadorDep, session: SessionDep
) -> SectorOut:
    try:
        return _sector(
            await clasificadores.modificar_sector(
                session, actor, codigo, cuerpo.nombre, cuerpo.activo
            )
        )
    except clasificadores.NoExiste as exc:
        raise HTTPException(404, "El sector no existe.") from exc
    except ClasificadorInvalido as exc:
        raise _error(exc) from exc


# --- Objetos del gasto ----------------------------------------------------------------------


class ObjetoOut(BaseModel):
    prefijo: str
    prefijo_formateado: str
    nombre: str
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


class ObjetoNuevo(BaseModel):
    prefijo: str = Field(max_length=20)
    nombre: str = Field(max_length=200)


class ObjetoCambio(BaseModel):
    nombre: str = Field(max_length=200)
    activo: bool


def _objeto(f: ObjetoGastoModel) -> ObjetoOut:
    return ObjetoOut(
        prefijo=f.prefijo,
        prefijo_formateado=formatear_prefijo_objeto(f.prefijo),
        nombre=f.nombre,
        activo=f.activo,
        actualizado_en=f.actualizado_en,
        actualizado_por=f.actualizado_por,
    )


@router.get("/objetos-gasto", response_model=list[ObjetoOut])
async def listar_objetos(_: ActorDep, session: SessionDep) -> list[ObjetoOut]:
    return [_objeto(f) for f in await clasificadores.listar_objetos(session)]


@router.post("/objetos-gasto", response_model=ObjetoOut, status_code=201)
async def crear_objeto(cuerpo: ObjetoNuevo, actor: ContadorDep, session: SessionDep) -> ObjetoOut:
    try:
        return _objeto(
            await clasificadores.crear_objeto(session, actor, cuerpo.prefijo, cuerpo.nombre)
        )
    except ClasificadorInvalido as exc:
        raise _error(exc) from exc


@router.put("/objetos-gasto/{prefijo}", response_model=ObjetoOut)
async def modificar_objeto(
    prefijo: str, cuerpo: ObjetoCambio, actor: ContadorDep, session: SessionDep
) -> ObjetoOut:
    try:
        return _objeto(
            await clasificadores.modificar_objeto(
                session, actor, prefijo, cuerpo.nombre, cuerpo.activo
            )
        )
    except clasificadores.NoExiste as exc:
        raise HTTPException(404, "El objeto del gasto no existe.") from exc
    except ClasificadorInvalido as exc:
        raise _error(exc) from exc


# --- Partidas -------------------------------------------------------------------------------


class PartidaOut(BaseModel):
    codigo: str
    codigo_formateado: str
    descripcion: str
    tipo: TipoPartida
    tipo_etiqueta: str
    objeto_prefijo: str | None
    asignacion: Asignacion | None
    asignacion_etiqueta: str
    sector_codigo: str | None
    sector_pendiente: bool
    activo: bool
    origen: str
    actualizado_en: datetime
    actualizado_por: str


class PartidaIn(BaseModel):
    codigo: str = Field(max_length=30)
    descripcion: str = Field(max_length=300)
    asignacion: Literal["directa", "compartida"] | None = None
    sector_codigo: str | None = Field(default=None, max_length=20)
    activo: bool = True


def _partida(f: PartidaModel) -> PartidaOut:
    tipo = TipoPartida(f.tipo)
    asig = Asignacion(f.asignacion) if f.asignacion else None
    return PartidaOut(
        codigo=f.codigo,
        codigo_formateado=formatear_codigo_partida(f.codigo),
        descripcion=f.descripcion,
        tipo=tipo,
        tipo_etiqueta=ETIQUETA_TIPO[tipo],
        objeto_prefijo=f.objeto_prefijo,
        asignacion=asig,
        asignacion_etiqueta=ETIQUETA_ASIGNACION[asig] if asig else "",
        sector_codigo=f.sector_codigo,
        sector_pendiente=asig is Asignacion.DIRECTA and f.sector_codigo is None,
        activo=f.activo,
        origen=f.origen,
        actualizado_en=f.actualizado_en,
        actualizado_por=f.actualizado_por,
    )


def _datos_partida(cuerpo: PartidaIn) -> DatosPartida:
    try:
        return DatosPartida.validar(
            cuerpo.codigo,
            cuerpo.descripcion,
            cuerpo.asignacion,
            cuerpo.sector_codigo or None,
            cuerpo.activo,
        )
    except ClasificadorInvalido as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/partidas", response_model=list[PartidaOut])
async def listar_partidas(
    _: ActorDep,
    session: SessionDep,
    q: Annotated[str, Query(max_length=100)] = "",
    tipo: Literal["", "gasto", "recurso"] = "",
    objeto: Annotated[str, Query(max_length=5)] = "",
    sector: Annotated[str, Query(max_length=20)] = "",
    solo_activas: bool = False,
) -> list[PartidaOut]:
    filas = await clasificadores.listar_partidas(session, q, tipo, objeto, sector, solo_activas)
    return [_partida(f) for f in filas]


@router.post("/partidas", response_model=PartidaOut, status_code=201)
async def crear_partida(cuerpo: PartidaIn, actor: ContadorDep, session: SessionDep) -> PartidaOut:
    datos = _datos_partida(cuerpo)
    try:
        return _partida(await clasificadores.crear_partida(session, actor, datos))
    except ClasificadorInvalido as exc:
        raise _error(exc) from exc


@router.put("/partidas/{codigo}", response_model=PartidaOut)
async def modificar_partida(
    codigo: str, cuerpo: PartidaIn, actor: ContadorDep, session: SessionDep
) -> PartidaOut:
    datos = _datos_partida(cuerpo)
    try:
        return _partida(await clasificadores.modificar_partida(session, actor, codigo, datos))
    except clasificadores.NoExiste as exc:
        raise HTTPException(404, "La partida no existe.") from exc
    except ClasificadorInvalido as exc:
        raise _error(exc) from exc


# --- Plan de cuentas ------------------------------------------------------------------------


class CuentaOut(BaseModel):
    id: uuid.UUID
    codigo: str
    nombre: str
    padre_id: uuid.UUID | None
    nivel: int
    imputable: bool
    activo: bool
    tiene_hijas: bool
    actualizado_en: datetime
    actualizado_por: str


class CuentaNueva(BaseModel):
    codigo: str = Field(max_length=40)
    nombre: str = Field(max_length=300)
    padre_id: uuid.UUID | None = None
    imputable: bool


class CuentaCambio(BaseModel):
    nombre: str = Field(max_length=300)
    imputable: bool
    activo: bool


class ImportacionIn(BaseModel):
    contenido: str = Field(max_length=MAXIMO_CSV)
    confirmar: bool = False


class ImportacionOut(BaseModel):
    cuentas: int
    errores: list[str]
    importado: bool


def _arbol(filas: list[CuentaModel]) -> list[CuentaOut]:
    por_id = {f.id: f for f in filas}
    con_hijas = {f.padre_id for f in filas if f.padre_id is not None}

    def nivel(f: CuentaModel) -> int:
        n, actual = 1, f
        while actual.padre_id is not None and actual.padre_id in por_id and n < 50:
            actual, n = por_id[actual.padre_id], n + 1
        return n

    return [
        CuentaOut(
            id=f.id,
            codigo=f.codigo,
            nombre=f.nombre,
            padre_id=f.padre_id,
            nivel=nivel(f),
            imputable=f.imputable,
            activo=f.activo,
            tiene_hijas=f.id in con_hijas,
            actualizado_en=f.actualizado_en,
            actualizado_por=f.actualizado_por,
        )
        for f in filas
    ]


@router.get("/cuentas", response_model=list[CuentaOut])
async def listar_cuentas(_: ActorDep, session: SessionDep) -> list[CuentaOut]:
    return _arbol(await plan_cuentas.listar(session))


@router.post("/cuentas", response_model=CuentaOut, status_code=201)
async def crear_cuenta(cuerpo: CuentaNueva, actor: ContadorDep, session: SessionDep) -> CuentaOut:
    try:
        fila = await plan_cuentas.crear(
            session, actor, cuerpo.codigo, cuerpo.nombre, cuerpo.padre_id, cuerpo.imputable
        )
    except CuentaInvalida as exc:
        raise _error(exc) from exc
    return next(c for c in _arbol(await plan_cuentas.listar(session)) if c.id == fila.id)


@router.put("/cuentas/{id_cuenta}", response_model=CuentaOut)
async def modificar_cuenta(
    id_cuenta: uuid.UUID, cuerpo: CuentaCambio, actor: ContadorDep, session: SessionDep
) -> CuentaOut:
    try:
        fila = await plan_cuentas.modificar(
            session, actor, id_cuenta, cuerpo.nombre, cuerpo.imputable, cuerpo.activo
        )
    except plan_cuentas.CuentaInexistente as exc:
        raise HTTPException(404, "La cuenta no existe.") from exc
    except CuentaInvalida as exc:
        raise _error(exc) from exc
    return next(c for c in _arbol(await plan_cuentas.listar(session)) if c.id == fila.id)


@router.post("/cuentas/importar", response_model=ImportacionOut)
async def importar_cuentas(
    cuerpo: ImportacionIn, actor: ContadorDep, session: SessionDep
) -> ImportacionOut:
    """Sin ``confirmar`` solo revisa la planilla y devuelve los errores."""
    plan = await plan_cuentas.importar(session, actor, cuerpo.contenido, cuerpo.confirmar)
    return ImportacionOut(
        cuentas=len(plan.filas),
        errores=plan.errores[:100],
        importado=cuerpo.confirmar and not plan.errores,
    )
