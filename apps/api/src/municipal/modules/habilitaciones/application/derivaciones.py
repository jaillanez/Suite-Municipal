"""Pedidos de inspección que llegan de Atención al Vecino, que sigue en Riva+.

Un dueño por dato: el reclamo, su estado y lo que se le contesta al vecino son de Riva+; ir a
mirar y cuándo se fue, de 1908. Riva+ avisa y después consulta; 1908 nunca escribe allá. Se
devuelve si ya se inspeccionó, no el resultado. No se reciben datos de quien reclama.

Riva+ se identifica con una clave (``MUNICIPAL_DERIVACIONES_CLAVE``). Sin clave, está apagado.
"""

from __future__ import annotations

import hmac
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.habilitaciones.application.servicio import NoExiste, Repetido, SinPermiso
from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida
from municipal.modules.habilitaciones.infrastructure.models import DerivacionModel
from municipal.shared.domain.tiempo import ahora_utc

ACTOR = "riva+"


def exigir_clave(cfg: Settings, recibida: str) -> None:
    esperada = cfg.derivaciones_clave.get_secret_value()
    if not esperada or not hmac.compare_digest(esperada.encode(), (recibida or "").encode()):
        raise SinPermiso("La clave de integración no es válida.")


def _registrar(session: AsyncSession, accion: str, d: uuid.UUID, codigo: str) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=ACTOR,
            accion=accion,
            entidad="derivacion",
            entidad_id=str(d),
            datos={"codigo": codigo},
        ),
    )


async def recibir(
    session: AsyncSession,
    *,
    externo_id: str,
    codigo: str,
    detalle: str,
    referencia: str,
    domicilio: str,
    lat: float | None,
    lon: float | None,
) -> DerivacionModel:
    """Repetir el aviso no lo duplica."""
    if not detalle.strip():
        raise HabilitacionInvalida("Falta qué hay que ir a mirar.")
    nueva = uuid.uuid4()
    creada = await session.scalar(
        insert(DerivacionModel)
        .values(
            id=nueva,
            externo_id=externo_id,
            codigo=codigo.strip(),
            detalle=detalle.strip()[:4000],
            referencia=referencia.strip(),
            domicilio=domicilio.strip(),
            lat=lat,
            lon=lon,
            estado="PENDIENTE",
            recibida_en=ahora_utc(),
        )
        .on_conflict_do_nothing(index_elements=["externo_id"])
        .returning(DerivacionModel.id)
    )
    if creada is not None:
        _registrar(session, "habilitaciones.derivacion_recibida", nueva, codigo)
        await session.commit()
    return await consultar(session, externo_id)


async def consultar(session: AsyncSession, externo_id: str) -> DerivacionModel:
    d: DerivacionModel | None = await session.scalar(
        select(DerivacionModel).where(DerivacionModel.externo_id == externo_id)
    )
    if d is None:
        raise NoExiste("Ese pedido no existe.")
    return d


async def anular(session: AsyncSession, externo_id: str) -> DerivacionModel:
    """Riva+ avisa que ya no hace falta ir. Si está en una ruta o ya se fue, no se anula."""
    d = await consultar(session, externo_id)
    await session.refresh(d, with_for_update=True)
    if d.estado == "ANULADA":
        return d
    if d.estado != "PENDIENTE":
        raise Repetido("Ya está en una ruta o ya se inspeccionó.")
    d.estado = "ANULADA"
    _registrar(session, "habilitaciones.derivacion_anulada", d.id, d.codigo)
    await session.commit()
    return d
