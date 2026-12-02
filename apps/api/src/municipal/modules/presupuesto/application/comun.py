"""Piezas comunes: alcance del usuario, ejercicio, partidas habilitadas y auditoría."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.contabilidad.infrastructure.models import PartidaModel, SectorModel
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.modules.presupuesto.domain.reglas import EstadoEjercicio, PresupuestoInvalido
from municipal.modules.presupuesto.infrastructure.models import (
    EjercicioModel,
    PartidaSectorModel,
    ResponsableModel,
)
from municipal.shared.domain.tiempo import ahora_utc


class NoExiste(LookupError):
    """El registro no existe o el usuario no lo puede ver. El mensaje es para el usuario."""


class SinPermiso(PermissionError):
    """El usuario no puede hacer esta acción. El mensaje es para el usuario."""


class Repetido(PresupuestoInvalido):
    """Ya existe un registro igual."""


@dataclass(frozen=True, slots=True)
class Alcance:
    """Qué puede ver y hacer el usuario en el presupuesto.

    Hacienda (rol ``presupuesto``) ve todos los sectores. Un responsable de sector ve solo el
    sector por el que responde, según la lista que Hacienda mantiene en la aplicación.
    """

    actor: Actor
    hacienda: bool
    sectores: frozenset[str] = field(default_factory=frozenset)

    def ve_sector(self, sector: str) -> bool:
        return self.hacienda or sector in self.sectores

    @property
    def participa(self) -> bool:
        return self.hacienda or bool(self.sectores)


async def alcance_de(session: AsyncSession, actor: Actor) -> Alcance:
    hacienda = actor.puede(Permiso.ADMINISTRAR_PRESUPUESTO)
    # Solo se reconoce a la persona por un correo que el proveedor de identidad verificó.
    email = actor.email.strip().lower() if actor.email_verificado else ""
    sectores: frozenset[str] = frozenset()
    if email:
        consulta = (
            select(ResponsableModel.sector_codigo)
            .join(SectorModel, SectorModel.codigo == ResponsableModel.sector_codigo)
            .where(
                ResponsableModel.email == email,
                ResponsableModel.activo.is_(True),
                SectorModel.activo.is_(True),
            )
        )
        sectores = frozenset((await session.execute(consulta)).scalars().all())
    return Alcance(actor, hacienda, sectores)


def exigir_hacienda(alcance: Alcance) -> None:
    if not alcance.hacienda:
        raise SinPermiso("Solo Hacienda puede hacer esta acción.")


def exigir_sector(alcance: Alcance, sector: str) -> None:
    if not alcance.ve_sector(sector):
        raise SinPermiso("No tenés acceso a ese sector.")


def firma(actor: Actor) -> str:
    return (actor.nombre or actor.id)[:120]


def evento(
    session: AsyncSession,
    actor: Actor,
    accion: str,
    entidad: str,
    clave: str,
    datos: dict[str, Any],
) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=actor.id,
            accion=accion,
            entidad=entidad,
            entidad_id=clave[:80],
            datos={**datos, "actor_nombre": actor.nombre},
        ),
    )


async def obtener_ejercicio(
    session: AsyncSession, anio: int, para_actualizar: bool = False
) -> EjercicioModel:
    fila = await session.get(EjercicioModel, anio, with_for_update=para_actualizar)
    if fila is None:
        raise NoExiste(f"No existe el ejercicio {anio}.")
    return fila


async def ejercicio_abierto(
    session: AsyncSession, anio: int, para_actualizar: bool = False
) -> EjercicioModel:
    fila = await obtener_ejercicio(session, anio, para_actualizar)
    if fila.estado != EstadoEjercicio.PREPARACION:
        raise PresupuestoInvalido(
            f"El anteproyecto {anio} está cerrado. Hacienda tiene que reabrirlo para hacer cambios."
        )
    return fila


def condicion_habilitada(sector: str) -> Any:
    """Partidas de gastos activas que el sector usa: sus directas y las compartidas habilitadas."""
    compartida_habilitada = exists().where(
        PartidaSectorModel.partida_codigo == PartidaModel.codigo,
        PartidaSectorModel.sector_codigo == sector,
    )
    return and_(
        PartidaModel.activo.is_(True),
        PartidaModel.tipo == "gasto",
        or_(
            and_(PartidaModel.asignacion == "directa", PartidaModel.sector_codigo == sector),
            and_(PartidaModel.asignacion == "compartida", compartida_habilitada),
        ),
    )


async def partidas_habilitadas(session: AsyncSession, sector: str) -> list[PartidaModel]:
    consulta = (
        select(PartidaModel).where(condicion_habilitada(sector)).order_by(PartidaModel.codigo)
    )
    return list((await session.execute(consulta)).scalars().all())


async def partida_habilitada(session: AsyncSession, codigo: str, sector: str) -> bool:
    consulta = select(PartidaModel.codigo).where(
        PartidaModel.codigo == codigo, condicion_habilitada(sector)
    )
    return (await session.execute(consulta)).first() is not None


async def sector_activo(session: AsyncSession, codigo: str) -> SectorModel:
    fila = await session.get(SectorModel, codigo)
    if fila is None or not fila.activo:
        raise PresupuestoInvalido("Elegí un sector válido.")
    return fila
