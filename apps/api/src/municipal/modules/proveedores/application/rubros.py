"""Alta, modificación y consulta de rubros, con auditoría."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.identidad.domain.actor import Actor
from municipal.modules.proveedores.domain.rubros import RubroInvalido, validar_nombre_rubro
from municipal.modules.proveedores.infrastructure.models import RubroModel
from municipal.shared.domain.tiempo import ahora_utc


class RubroInexistente(LookupError):
    pass


async def listar(session: AsyncSession, solo_activos: bool = False) -> list[RubroModel]:
    consulta = select(RubroModel).order_by(RubroModel.activo.desc(), func.lower(RubroModel.nombre))
    if solo_activos:
        consulta = consulta.where(RubroModel.activo.is_(True))
    return list((await session.execute(consulta)).scalars().all())


async def _repetido(session: AsyncSession, nombre: str, excepto: uuid.UUID | None = None) -> bool:
    consulta = select(RubroModel.id).where(func.lower(RubroModel.nombre) == nombre.lower())
    if excepto is not None:
        consulta = consulta.where(RubroModel.id != excepto)
    return (await session.execute(consulta)).first() is not None


def _evento(
    actor: Actor, accion: str, fila: RubroModel, datos: dict[str, object]
) -> EventoAuditoria:
    return EventoAuditoria(
        ocurrido_en=fila.actualizado_en,
        actor_id=actor.id,
        accion=accion,
        entidad="rubro",
        entidad_id=str(fila.id),
        datos={**datos, "actor_nombre": actor.nombre},
    )


async def crear(session: AsyncSession, actor: Actor, nombre: str) -> RubroModel:
    limpio = validar_nombre_rubro(nombre)
    if await _repetido(session, limpio):
        raise RubroInvalido("Ya existe un rubro con ese nombre.")
    fila = RubroModel(
        id=uuid.uuid7(),
        nombre=limpio,
        activo=True,
        actualizado_en=ahora_utc(),
        actualizado_por=actor.nombre or actor.id,
    )
    session.add(fila)
    registrar_evento(session, _evento(actor, "crear_rubro", fila, {"nombre": limpio}))
    await session.commit()
    return fila


async def modificar(
    session: AsyncSession, actor: Actor, id_rubro: uuid.UUID, nombre: str, activo: bool
) -> RubroModel:
    limpio = validar_nombre_rubro(nombre)
    fila = (
        await session.execute(select(RubroModel).where(RubroModel.id == id_rubro).with_for_update())
    ).scalar_one_or_none()
    if fila is None:
        raise RubroInexistente(str(id_rubro))
    if await _repetido(session, limpio, excepto=id_rubro):
        raise RubroInvalido("Ya existe un rubro con ese nombre.")
    anterior = {"nombre": fila.nombre, "activo": fila.activo}
    nuevo = {"nombre": limpio, "activo": activo}
    if anterior != nuevo:
        fila.nombre, fila.activo = limpio, activo
        fila.actualizado_en = ahora_utc()
        fila.actualizado_por = actor.nombre or actor.id
        registrar_evento(
            session,
            _evento(actor, "modificar_rubro", fila, {"anterior": anterior, "nuevo": nuevo}),
        )
    await session.commit()
    return fila
