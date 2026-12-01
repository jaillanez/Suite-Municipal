"""Registro de eventos de auditoría dentro de la misma transacción de la operación auditada.

Si la operación se revierte, el evento también: nunca queda registrada una acción que no ocurrió,
ni una acción sin su registro.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.auditoria.infrastructure.models import EventoModel


def registrar_evento(session: AsyncSession, evento: EventoAuditoria) -> uuid.UUID:
    """Agrega el evento a la sesión. El commit lo hace quien maneja la transacción."""
    id_evento = uuid.uuid7()
    session.add(
        EventoModel(
            id=id_evento,
            ocurrido_en=evento.ocurrido_en,
            actor_id=evento.actor_id,
            accion=evento.accion,
            entidad=evento.entidad,
            entidad_id=evento.entidad_id,
            datos=dict(evento.datos),
        )
    )
    return id_evento
