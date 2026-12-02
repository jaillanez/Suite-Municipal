"""Motor asincrónico, sesiones y base declarativa. Única capa que conoce SQLAlchemy."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from municipal.config import Settings, get_settings

# Nombres de restricciones estables: Alembic genera migraciones reproducibles.
CONVENCION_NOMBRES = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base común a todos los modelos. Cada módulo usa su propio esquema de PostgreSQL."""

    metadata = MetaData(naming_convention=CONVENCION_NOMBRES)


_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def crear_engine(settings: Settings | None = None) -> AsyncEngine:
    cfg = settings or get_settings()
    return create_async_engine(
        str(cfg.database_url),
        pool_size=cfg.database_pool_size,
        pool_pre_ping=True,
        connect_args={"application_name": "suite-municipal-api"},
        # Un error de SQL no lleva a los logs los valores de los parámetros.
        hide_parameters=True,
    )


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = crear_engine()
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _sessionmaker


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


async def cerrar_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
