from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.identidad.api.deps import ActorDep, requiere
from municipal.modules.identidad.application import ingreso
from municipal.modules.identidad.domain.actor import PERMISOS_POR_ROL, Actor, Permiso, Rol
from municipal.modules.identidad.domain.ingreso import enmascarar_dni
from municipal.modules.identidad.infrastructure.models import UsuarioModel
from municipal.modules.identidad.infrastructure.verificador import TokenInvalido
from municipal.shared.infrastructure.database import get_session

logger = logging.getLogger("municipal.identidad")

router = APIRouter(prefix="/api/v1/sesion", tags=["sesión"])
usuarios_router = APIRouter(prefix="/api/v1/usuarios", tags=["usuarios"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
AdminDep = Annotated[Actor, Depends(requiere(Permiso.CONFIGURAR))]

DATOS_INCORRECTOS = "DNI o contraseña incorrectos. Son los mismos de Riva+."
SIN_SERVICIO = (
    "No pudimos comprobar tus datos con Riva+ en este momento. Probá de nuevo en unos minutos."
)
INACTIVO = "Tu usuario de 1908 está desactivado. Pedile a un administrador que lo active."
RENOVACION_INVALIDA = "Tu sesión venció. Ingresá de nuevo."


class SesionOut(BaseModel):
    id: str
    nombre: str
    email: str
    roles: list[str]
    permisos: list[str]


@router.get("", response_model=SesionOut)
async def sesion_actual(actor: ActorDep) -> SesionOut:
    return SesionOut(
        id=actor.id,
        nombre=actor.nombre,
        email=actor.email,
        roles=sorted(actor.roles),
        permisos=sorted(actor.permisos),
    )


class IngresoIn(BaseModel):
    dni: str = Field(min_length=1, max_length=20)
    password: str = Field(min_length=1, max_length=200)


class RenovarIn(BaseModel):
    renovacion: str = Field(min_length=1, max_length=4000)


class TokensOut(BaseModel):
    acceso: str
    renovacion: str
    vence_en: int


def _out(t: ingreso.Tokens) -> TokensOut:
    return TokensOut(acceso=t.acceso, renovacion=t.renovacion, vence_en=t.vence_en)


@router.post("/ingresar", response_model=TokensOut)
async def ingresar(datos: IngresoIn, session: SessionDep, settings: SettingsDep) -> TokensOut:
    """Lo llama el servidor del portal (nunca el navegador) con lo que escribió la persona."""
    try:
        return _out(await ingreso.ingresar(settings, session, datos.dni, datos.password))
    except ingreso.IngresoInvalido:
        raise HTTPException(401, DATOS_INCORRECTOS) from None
    except ingreso.IngresoLimitado as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.segundos)}) from None
    except ingreso.UsuarioInactivo:
        raise HTTPException(403, INACTIVO) from None
    except ingreso.IdentidadNoDisponible:
        raise HTTPException(503, SIN_SERVICIO) from None


@router.post("/renovar", response_model=TokensOut)
async def renovar(datos: RenovarIn, session: SessionDep, settings: SettingsDep) -> TokensOut:
    try:
        return _out(await ingreso.renovar(settings, session, datos.renovacion))
    except TokenInvalido:
        raise HTTPException(401, RENOVACION_INVALIDA) from None


# --------------------------------------------------------------------------- usuarios
class RolOut(BaseModel):
    clave: str
    permisos: list[str]


class UsuarioOut(BaseModel):
    id: uuid.UUID
    dni: str  # enmascarado
    nombre: str
    email: str
    roles: list[str]
    activo: bool
    administrador_fijo: bool
    ingreso: bool  # ya entró alguna vez
    ultimo_ingreso: datetime | None
    actualizado_por: str


class UsuarioNuevoIn(BaseModel):
    dni: str = Field(min_length=1, max_length=20)
    nombre: str = Field(min_length=1, max_length=160)
    roles: list[str] = Field(max_length=20)


class UsuarioCambioIn(BaseModel):
    roles: list[str] = Field(max_length=20)
    activo: bool


def _usuario(settings: Settings, f: UsuarioModel) -> UsuarioOut:
    return UsuarioOut(
        id=f.id,
        dni=enmascarar_dni(f.dni),
        nombre=f.nombre,
        email=f.email,
        roles=sorted(f.roles),
        activo=f.activo,
        administrador_fijo=ingreso.es_administrador_fijo(settings, f),
        ingreso=f.id_externo is not None,
        ultimo_ingreso=f.ultimo_ingreso,
        actualizado_por=f.actualizado_por,
    )


@usuarios_router.get("/roles", response_model=list[RolOut])
async def roles(_: AdminDep) -> list[RolOut]:
    return [RolOut(clave=r.value, permisos=sorted(PERMISOS_POR_ROL[r])) for r in Rol]


@usuarios_router.get("", response_model=list[UsuarioOut])
async def listar(_: AdminDep, session: SessionDep, settings: SettingsDep) -> list[UsuarioOut]:
    return [_usuario(settings, f) for f in await ingreso.listar(session)]


@usuarios_router.post("", response_model=UsuarioOut, status_code=201)
async def agregar(
    datos: UsuarioNuevoIn, actor: AdminDep, session: SessionDep, settings: SettingsDep
) -> UsuarioOut:
    try:
        fila = await ingreso.agregar(session, actor, datos.dni, datos.nombre, datos.roles)
    except ingreso.UsuarioInvalido as exc:
        raise HTTPException(422, str(exc)) from None
    return _usuario(settings, fila)


@usuarios_router.put("/{usuario_id}", response_model=UsuarioOut)
async def modificar(
    usuario_id: uuid.UUID,
    datos: UsuarioCambioIn,
    actor: AdminDep,
    session: SessionDep,
    settings: SettingsDep,
) -> UsuarioOut:
    try:
        fila = await ingreso.modificar(
            settings, session, actor, usuario_id, datos.roles, datos.activo
        )
    except ingreso.UsuarioNoEncontrado as exc:
        raise HTTPException(404, str(exc)) from None
    except ingreso.UsuarioInvalido as exc:
        raise HTTPException(422, str(exc)) from None
    return _usuario(settings, fila)
