"""Solicitudes repetidas: la misma persona cargó el trámite más de una vez.

Queda una sola en la bandeja. Las otras no se borran ni se mueven: apuntan a la que queda, que
muestra los papeles y el historial de todas, y sus códigos y enlaces abren esa. Separarlas es quitar
esa referencia: cada una vuelve con lo suyo y en el estado que tenía.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.habilitaciones.application.servicio import (
    NoExiste,
    _historial_solicitud,
    exigir_opera,
    numero_solicitud,
)
from municipal.modules.habilitaciones.domain.reglas import (
    ESTADOS_ABIERTOS,
    EstadoSolicitud,
    HabilitacionInvalida,
)
from municipal.modules.habilitaciones.infrastructure.models import SolicitudModel
from municipal.shared.domain.tiempo import ahora_utc

ABIERTAS = tuple(e.value for e in ESTADOS_ABIERTOS)


async def repetidas_de(session: AsyncSession, s: SolicitudModel) -> list[SolicitudModel]:
    """Las otras solicitudes abiertas de la misma persona, que se le pueden unir."""
    if not s.dni or s.unificada_en_id is not None or s.estado not in ABIERTAS:
        return []
    con_otras = select(SolicitudModel.unificada_en_id).where(
        SolicitudModel.unificada_en_id.is_not(None)
    )
    filas = await session.scalars(
        select(SolicitudModel)
        .where(
            SolicitudModel.dni == s.dni,
            SolicitudModel.id != s.id,
            SolicitudModel.estado.in_(ABIERTAS),
            SolicitudModel.unificada_en_id.is_(None),
            SolicitudModel.id.not_in(con_otras),
        )
        .order_by(SolicitudModel.presentada_en)
    )
    return list(filas)


async def unificadas_en(session: AsyncSession, id_solicitud: uuid.UUID) -> list[SolicitudModel]:
    filas = await session.scalars(
        select(SolicitudModel)
        .where(SolicitudModel.unificada_en_id == id_solicitud)
        .order_by(SolicitudModel.presentada_en)
    )
    return list(filas)


async def _bloquear(
    session: AsyncSession, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, SolicitudModel]:
    # Siempre en el mismo orden, para que dos personas a la vez no se traben entre sí.
    filas = await session.scalars(
        select(SolicitudModel)
        .where(SolicitudModel.id.in_(ids))
        .order_by(SolicitudModel.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {s.id: s for s in filas}


async def unificar(
    session: AsyncSession, alcance: Alcance, queda: uuid.UUID, otras: Sequence[uuid.UUID]
) -> SolicitudModel:
    """Une ``otras`` a ``queda``. No avisa por correo: el titular sigue con cualquiera de sus
    códigos. Quien llama confirma la transacción."""
    await exigir_opera(session, alcance)
    ids = set(otras) - {queda}
    if not ids:
        raise HabilitacionInvalida("Elegí al menos una solicitud repetida.")
    filas = await _bloquear(session, [queda, *ids])
    if len(filas) != len(ids) + 1:
        raise NoExiste("Una de las solicitudes no existe.")
    principal = filas.pop(queda)
    if principal.unificada_en_id is not None:
        raise HabilitacionInvalida("Esta solicitud ya está unificada en otra.")
    if any(s.estado not in ABIERTAS for s in (principal, *filas.values())):
        raise HabilitacionInvalida("Solo se unifican solicitudes que no están resueltas.")
    if not principal.dni or any(s.dni != principal.dni for s in filas.values()):
        raise HabilitacionInvalida("Solo se unifican solicitudes del mismo titular (mismo DNI).")
    for s in filas.values():
        if s.unificada_en_id is not None or await unificadas_en(session, s.id):
            raise HabilitacionInvalida(
                f"La solicitud {numero_solicitud(s)} ya está unificada: separala primero."
            )
    por, momento = _firma(alcance.actor), ahora_utc()
    ordenadas = sorted(filas.values(), key=lambda s: s.presentada_en)
    for s in ordenadas:
        s.unificada_en_id = principal.id
        s.actualizado_en = momento
        _historial_solicitud(
            session, s, s.estado, f"Se unificó en la solicitud {numero_solicitud(principal)}.", por
        )
        _evento(
            session,
            alcance.actor,
            "habilitaciones.solicitud_unificada",
            "solicitud",
            str(s.id),
            {"queda": str(principal.id)},
        )
    principal.actualizado_en = momento
    numeros = ", ".join(numero_solicitud(s) for s in ordenadas)
    _historial_solicitud(
        session, principal, principal.estado, f"Se le unificaron las repetidas: {numeros}.", por
    )
    await session.flush()
    return principal


async def separar(
    session: AsyncSession, alcance: Alcance, id_solicitud: uuid.UUID
) -> SolicitudModel:
    """Deshace la unión de una: vuelve a la bandeja con sus papeles y su estado."""
    await exigir_opera(session, alcance)
    s = await session.get(SolicitudModel, id_solicitud)
    if s is None:
        raise NoExiste("La solicitud no existe.")
    if s.unificada_en_id is None:
        raise HabilitacionInvalida("Esta solicitud no está unificada.")
    filas = await _bloquear(session, [s.id, s.unificada_en_id])
    if s.unificada_en_id not in filas:  # otra persona la separó recién
        raise HabilitacionInvalida("Esta solicitud no está unificada.")
    principal = filas[s.unificada_en_id]
    if principal.estado == EstadoSolicitud.APROBADA.value:
        raise HabilitacionInvalida(
            f"La solicitud {numero_solicitud(principal)} ya se aprobó con estos papeles: "
            "no se puede separar."
        )
    por, momento = _firma(alcance.actor), ahora_utc()
    s.unificada_en_id = None
    s.actualizado_en = principal.actualizado_en = momento
    _historial_solicitud(
        session, s, s.estado, f"Se separó de la solicitud {numero_solicitud(principal)}.", por
    )
    _historial_solicitud(
        session, principal, principal.estado, f"Se separó la solicitud {numero_solicitud(s)}.", por
    )
    _evento(
        session,
        alcance.actor,
        "habilitaciones.solicitud_separada",
        "solicitud",
        str(s.id),
        {"estaba_en": str(principal.id)},
    )
    await session.flush()
    return s
