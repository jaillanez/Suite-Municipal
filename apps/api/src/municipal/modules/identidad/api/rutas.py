from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from municipal.modules.identidad.api.deps import IdentificadoDep

router = APIRouter(prefix="/api/v1/sesion", tags=["sesión"])


class SesionOut(BaseModel):
    id: str
    nombre: str
    email: str
    roles: list[str]
    permisos: list[str]


@router.get("", response_model=SesionOut)
async def sesion_actual(actor: IdentificadoDep) -> SesionOut:
    return SesionOut(
        id=actor.id,
        nombre=actor.nombre,
        email=actor.email,
        roles=sorted(actor.roles),
        permisos=sorted(actor.permisos),
    )
