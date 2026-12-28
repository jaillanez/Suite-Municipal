"""Las solicitudes que ve cada cuenta del portal del comercio (Mi cuenta).

La única llave es el correo que la cuenta tiene confirmado: conocer el código no alcanza. Si con un
mismo correo hay solicitudes de más de un DNI (un gestor, un familiar, un error al cargar), no se
sabe de quién es ese correo: ninguna se muestra hasta que la oficina de Comercio la revisa y la
habilita. Mientras tanto se siguen con su código.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from municipal.config import Settings
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.habilitaciones.application.servicio import (
    ArchivoRecibido,
    NoExiste,
    _completar,
    _historial_solicitud,
    exigir_opera,
)
from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida
from municipal.modules.habilitaciones.infrastructure.models import SolicitudModel
from municipal.shared.domain.tiempo import ahora_utc

S = SolicitudModel
_otra = aliased(SolicitudModel)
# Las traídas de suite-tarjeta conservan el correo como se escribió; el de la cuenta, en minúsculas.
_correo = func.lower(func.btrim(S.email))
_compartido = and_(
    _correo != "",
    exists().where(func.lower(func.btrim(_otra.email)) == _correo, _otra.dni != S.dni),
)
_se_ve = or_(S.correo_revisado.is_(True), ~_compartido)


def _suyas(correo: str) -> ColumnElement[bool]:
    return and_(_correo == correo, _se_ve)


async def solicitudes(session: AsyncSession, correo: str) -> list[SolicitudModel]:
    """De las unificadas muestra solo la que quedó, si también la ve esa cuenta."""
    ve = select(S.id).where(_suyas(correo))
    filas = await session.scalars(
        select(S)
        .where(_suyas(correo), or_(S.unificada_en_id.is_(None), S.unificada_en_id.not_in(ve)))
        .order_by(S.presentada_en.desc())
        .limit(100)
    )
    return list(filas)


async def hay_por_revisar(session: AsyncSession, correo: str) -> bool:
    return bool(await session.scalar(select(exists().where(_correo == correo, ~_se_ve))))


async def solicitud(
    session: AsyncSession, correo: str, id_: uuid.UUID, para_modificar: bool = False
) -> SolicitudModel:
    consulta = select(S).where(S.id == id_, _suyas(correo))
    if para_modificar:
        consulta = consulta.with_for_update()
    s = (await session.execute(consulta)).scalar_one_or_none()
    if s is None:
        raise NoExiste("No encontramos esa solicitud en tu cuenta.")
    return s


async def completar(
    session: AsyncSession,
    cfg: Settings,
    correo: str,
    id_: uuid.UUID,
    recibidos: Sequence[ArchivoRecibido],
) -> SolicitudModel:
    s = await solicitud(session, correo, id_, para_modificar=True)
    return await _completar(session, cfg, s, recibidos)


async def correo_compartido(session: AsyncSession, id_: uuid.UUID) -> bool:
    return bool(await session.scalar(select(exists().where(S.id == id_, _compartido))))


async def por_revisar(session: AsyncSession, filas: Sequence[SolicitudModel]) -> set[uuid.UUID]:
    """De ``filas``, las que Mi cuenta no muestra hasta que la oficina revise el correo."""
    return set(await session.scalars(select(S.id).where(S.id.in_([f.id for f in filas]), ~_se_ve)))


async def revisar_correo(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID, mostrar: bool
) -> SolicitudModel:
    """La oficina decide si la cuenta de ese correo ve esta solicitud. No cambia ningún dato."""
    await exigir_opera(session, alcance)
    s = await session.get(S, id_, with_for_update=True)
    if s is None:
        raise NoExiste("La solicitud no existe.")
    if s.correo_revisado == mostrar:
        return s
    if mostrar and not await correo_compartido(session, id_):
        raise HabilitacionInvalida("El correo de esta solicitud no figura con otro DNI.")
    s.correo_revisado = mostrar
    s.actualizado_en = ahora_utc()
    detalle = (
        "Se revisó el correo: quien lo tenga ve esta solicitud en Mi cuenta."
        if mostrar
        else "Dejó de verse en Mi cuenta: el correo figura con más de un DNI."
    )
    _historial_solicitud(session, s, s.estado, detalle, _firma(alcance.actor))
    _evento(
        session,
        alcance.actor,
        "habilitaciones.solicitud_correo_revisado",
        "solicitud",
        str(s.id),
        {"mostrar": mostrar},
    )
    await session.flush()
    return s
