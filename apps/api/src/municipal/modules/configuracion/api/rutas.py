"""Datos fijos del municipio (nombre y provincia), de solo lectura.

El sistema es exclusivo de la Municipalidad de Rivadavia: estos valores no se modifican desde la
aplicación. Se exponen sin sesión porque los usan la página pública y los documentos impresos.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.configuracion.application import servicio
from municipal.shared.infrastructure.database import get_session

router_publico = APIRouter(prefix="/api/v1/publico", tags=["público"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router_publico.get("/municipio")
async def datos_publicos(session: SessionDep) -> dict[str, str]:
    return {p.definicion.clave: p.valor for p in await servicio.listar(session, solo_publicos=True)}
