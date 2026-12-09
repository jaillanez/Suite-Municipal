"""API del asistente del expediente: resumen del circuito y próximo paso.

Los permisos se controlan en los servicios de cada módulo (el expediente tiene que ser visible);
acá solo se traducen sus errores.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.asistente.application import circuito
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/asistente", tags=["asistente"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(404, str(exc))
    return HTTPException(403, str(exc))


class EtapaOut(BaseModel):
    clave: str
    nombre: str
    estado: str


class CompraOut(BaseModel):
    pedido_id: uuid.UUID
    pedido: str
    importe_adjudicado: Decimal | None
    preventiva: str | None
    decreto: str | None
    orden_pago: str | None


class ProximoOut(BaseModel):
    texto: str
    oficina: str | None
    destino: str | None
    te_toca: bool
    pase_sugerido: str | None


class CircuitoOut(BaseModel):
    expediente_id: uuid.UUID
    compra: CompraOut | None
    etapas: list[EtapaOut]
    proximo: ProximoOut | None
    dias_en_oficina: int


@router.get("/expedientes/{id_expediente}/circuito", response_model=CircuitoOut)
async def circuito_de_expediente(
    id_expediente: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> CircuitoOut:
    try:
        r = await circuito.resumen(session, alcance, id_expediente)
    except (LookupError, PermissionError) as exc:
        raise _error(exc) from exc
    c = r.compra
    p = r.proximo
    return CircuitoOut(
        expediente_id=r.expediente_id,
        compra=CompraOut(
            pedido_id=c.pedido_id,
            pedido=c.pedido,
            importe_adjudicado=c.importe_adjudicado,
            preventiva=c.preventiva,
            decreto=c.decreto,
            orden_pago=c.orden_pago,
        )
        if c
        else None,
        etapas=[EtapaOut(clave=e.clave, nombre=e.nombre, estado=e.estado.value) for e in r.etapas],
        proximo=ProximoOut(
            texto=p.texto,
            oficina=p.oficina,
            destino=p.destino.value if p.destino else None,
            te_toca=p.te_toca,
            pase_sugerido=p.pase_sugerido,
        )
        if p
        else None,
        dias_en_oficina=r.dias_en_oficina,
    )
