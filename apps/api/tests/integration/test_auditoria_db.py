"""Requieren PostgreSQL con las migraciones aplicadas (`alembic upgrade head`)."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from municipal.config import get_settings
from municipal.main import crear_app
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.auditoria.infrastructure.models import EventoModel
from municipal.shared.infrastructure.database import crear_engine

pytestmark = pytest.mark.integration


def _dsn(url: object) -> str:
    return str(url).replace("postgresql+psycopg://", "postgresql://")


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = crear_engine(get_settings())
    async with async_sessionmaker(engine, expire_on_commit=False)() as s:
        yield s
    await engine.dispose()


def test_salud_de_la_base() -> None:
    with TestClient(crear_app()) as cliente:
        respuesta = cliente.get("/health/db")
    assert respuesta.status_code == 200
    assert respuesta.json()["base_de_datos"] == "ok"


async def test_registra_evento_en_la_transaccion(session: AsyncSession) -> None:
    actor = f"prueba-{uuid.uuid4()}"
    id_evento = registrar_evento(
        session,
        EventoAuditoria(datetime.now(UTC), actor, "crear", "prueba", "1", {"campo": "valor"}),
    )
    await session.commit()
    guardado = (
        await session.execute(select(EventoModel).where(EventoModel.id == id_evento))
    ).scalar_one()
    assert guardado.actor_id == actor
    assert guardado.datos == {"campo": "valor"}


async def test_evento_revertido_no_queda(session: AsyncSession) -> None:
    actor = f"prueba-{uuid.uuid4()}"
    registrar_evento(session, EventoAuditoria(datetime.now(UTC), actor, "crear", "prueba"))
    await session.rollback()
    encontrados = (
        await session.execute(select(EventoModel).where(EventoModel.actor_id == actor))
    ).all()
    assert encontrados == []


@pytest.mark.parametrize(
    "sentencia",
    ["UPDATE auditoria.evento SET accion = 'x'", "DELETE FROM auditoria.evento"],
)
def test_rol_de_la_app_no_puede_modificar_ni_borrar(sentencia: str) -> None:
    with (
        psycopg.connect(_dsn(get_settings().database_url)) as conexion,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conexion.execute(sentencia)


def test_ni_el_dueno_puede_borrar_eventos() -> None:
    with (
        psycopg.connect(_dsn(get_settings().database_migrator_url)) as conexion,
        pytest.raises(psycopg.errors.RaiseException, match="solo agregado"),
    ):
        conexion.execute("DELETE FROM auditoria.evento")
