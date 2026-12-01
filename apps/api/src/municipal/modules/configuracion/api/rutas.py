from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.configuracion.application import servicio
from municipal.modules.configuracion.domain.parametros import ValorInvalido
from municipal.modules.identidad.api.deps import ActorDep, requiere
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/configuracion", tags=["configuración"])
router_publico = APIRouter(prefix="/api/v1/publico", tags=["público"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


class ParametroOut(BaseModel):
    clave: str
    etiqueta: str
    ayuda: str
    largo_maximo: int
    valor: str
    actualizado_en: datetime
    actualizado_por: str


class ModificarIn(BaseModel):
    valor: str = Field(max_length=500)


def _salida(p: servicio.Parametro) -> ParametroOut:
    d = p.definicion
    return ParametroOut(
        clave=d.clave,
        etiqueta=d.etiqueta,
        ayuda=d.ayuda,
        largo_maximo=d.largo_maximo,
        valor=p.valor,
        actualizado_en=p.actualizado_en,
        actualizado_por=p.actualizado_por,
    )


@router.get("/parametros", response_model=list[ParametroOut])
async def listar_parametros(_: ActorDep, session: SessionDep) -> list[ParametroOut]:
    return [_salida(p) for p in await servicio.listar(session)]


@router.put("/parametros/{clave}", response_model=ParametroOut)
async def modificar_parametro(
    clave: str,
    cuerpo: ModificarIn,
    actor: Annotated[Actor, Depends(requiere(Permiso.CONFIGURAR))],
    session: SessionDep,
) -> ParametroOut:
    try:
        return _salida(await servicio.modificar(session, actor, clave, cuerpo.valor))
    except servicio.ParametroInexistente as exc:
        raise HTTPException(404, "El parámetro no existe") from exc
    except ValorInvalido as exc:
        raise HTTPException(422, str(exc)) from exc


@router_publico.get("/municipio")
async def datos_publicos(session: SessionDep) -> dict[str, str]:
    return {p.definicion.clave: p.valor for p in await servicio.listar(session, solo_publicos=True)}
