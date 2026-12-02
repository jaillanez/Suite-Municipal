from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.identidad.api.deps import ActorDep, requiere
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.modules.proveedores.application import documentos, rubros
from municipal.modules.proveedores.domain.documentos import (
    LARGO_DESCRIPCION,
    LARGO_NOMBRE,
    DatosDocumento,
    DocumentoInvalido,
)
from municipal.modules.proveedores.domain.rubros import LARGO_NOMBRE_RUBRO, RubroInvalido
from municipal.modules.proveedores.infrastructure.models import DocumentoRequeridoModel, RubroModel
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/proveedores", tags=["proveedores"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdministradorDep = Annotated[Actor, Depends(requiere(Permiso.CONFIGURAR))]


class DocumentoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    descripcion: str
    obligatorio: bool
    exige_vencimiento: bool
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


class DocumentoIn(BaseModel):
    nombre: str = Field(max_length=LARGO_NOMBRE + 50)
    descripcion: str = Field(default="", max_length=LARGO_DESCRIPCION + 50)
    obligatorio: bool
    exige_vencimiento: bool
    activo: bool = True


def _salida(f: DocumentoRequeridoModel) -> DocumentoOut:
    return DocumentoOut.model_validate(f, from_attributes=True)


def _validar(cuerpo: DocumentoIn) -> DatosDocumento:
    try:
        return DatosDocumento.validar(
            cuerpo.nombre,
            cuerpo.descripcion,
            cuerpo.obligatorio,
            cuerpo.exige_vencimiento,
            cuerpo.activo,
        )
    except DocumentoInvalido as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/documentos-requeridos", response_model=list[DocumentoOut])
async def listar_documentos(_: ActorDep, session: SessionDep) -> list[DocumentoOut]:
    return [_salida(f) for f in await documentos.listar(session)]


@router.post("/documentos-requeridos", response_model=DocumentoOut, status_code=201)
async def crear_documento(
    cuerpo: DocumentoIn, actor: AdministradorDep, session: SessionDep
) -> DocumentoOut:
    datos = _validar(cuerpo)
    try:
        return _salida(await documentos.crear(session, actor, datos))
    except DocumentoInvalido as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/documentos-requeridos/{id_documento}", response_model=DocumentoOut)
async def modificar_documento(
    id_documento: uuid.UUID, cuerpo: DocumentoIn, actor: AdministradorDep, session: SessionDep
) -> DocumentoOut:
    datos = _validar(cuerpo)
    try:
        return _salida(await documentos.modificar(session, actor, id_documento, datos))
    except documentos.DocumentoInexistente as exc:
        raise HTTPException(404, "El documento no existe.") from exc
    except DocumentoInvalido as exc:
        raise HTTPException(409, str(exc)) from exc


class RubroConfigOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activo: bool
    actualizado_en: datetime
    actualizado_por: str


class RubroIn(BaseModel):
    nombre: str = Field(max_length=LARGO_NOMBRE_RUBRO + 50)
    activo: bool = True


def _rubro(f: RubroModel) -> RubroConfigOut:
    return RubroConfigOut.model_validate(f, from_attributes=True)


@router.get("/rubros", response_model=list[RubroConfigOut])
async def listar_rubros(_: ActorDep, session: SessionDep) -> list[RubroConfigOut]:
    return [_rubro(f) for f in await rubros.listar(session)]


@router.post("/rubros", response_model=RubroConfigOut, status_code=201)
async def crear_rubro(
    cuerpo: RubroIn, actor: AdministradorDep, session: SessionDep
) -> RubroConfigOut:
    try:
        return _rubro(await rubros.crear(session, actor, cuerpo.nombre))
    except RubroInvalido as exc:
        codigo = 409 if "Ya existe" in str(exc) else 422
        raise HTTPException(codigo, str(exc)) from exc


@router.put("/rubros/{id_rubro}", response_model=RubroConfigOut)
async def modificar_rubro(
    id_rubro: uuid.UUID, cuerpo: RubroIn, actor: AdministradorDep, session: SessionDep
) -> RubroConfigOut:
    try:
        return _rubro(
            await rubros.modificar(session, actor, id_rubro, cuerpo.nombre, cuerpo.activo)
        )
    except rubros.RubroInexistente as exc:
        raise HTTPException(404, "El rubro no existe.") from exc
    except RubroInvalido as exc:
        codigo = 409 if "Ya existe" in str(exc) else 422
        raise HTTPException(codigo, str(exc)) from exc
