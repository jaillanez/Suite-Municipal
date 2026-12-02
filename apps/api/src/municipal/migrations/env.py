"""Entorno de Alembic. Corre con el rol dueño del esquema; la URL sale de la configuración."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from municipal.config import get_settings
from municipal.modules.auditoria.infrastructure import models as _auditoria  # noqa: F401
from municipal.modules.configuracion.infrastructure import models as _configuracion  # noqa: F401
from municipal.modules.contabilidad.infrastructure import models as _contabilidad  # noqa: F401
from municipal.modules.proveedores.infrastructure import models as _proveedores  # noqa: F401
from municipal.shared.infrastructure.database import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
url = str(get_settings().database_migrator_url)


def run_migrations_offline() -> None:
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_schemas=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, include_schemas=True
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
