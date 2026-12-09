"""Usuarios de 1908: ingreso con DNI y contraseña de Riva+ y roles asignados en 1908.

- `usuario`: una persona que puede entrar, con sus roles de 1908. Sin contraseña (es la de Riva+).
- `intento_fallido`: ingresos rechazados por DNI (guardado como sha256), para frenar a quien prueba
  contraseñas. La aplicación solo agrega filas.
- `usuario_prueba`: usuarios FICTICIOS (DNI 99xxxxxx) para desarrollo y el servidor de pruebas.
  La aplicación solo los lee; los carga `python -m municipal.modules.identidad.usuarios_prueba`.

Revision ID: 0028_usuarios
Revises: 0027_asistente
Create Date: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0028_usuarios"
down_revision: str | None = "0027_asistente"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

I = "identidad"  # noqa: E741
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {I}")
    op.create_table(
        "usuario",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dni", sa.String(9), nullable=False),
        sa.Column("id_externo", sa.String(80), nullable=True),
        sa.Column("nombre", sa.String(160), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("email_verificado", sa.Boolean(), nullable=False),
        sa.Column("roles", postgresql.ARRAY(sa.String(40)), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.Column("ultimo_ingreso", TS, nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usuario")),
        sa.UniqueConstraint("dni", name=op.f("uq_usuario_dni")),
        sa.UniqueConstraint("id_externo", name=op.f("uq_usuario_id_externo")),
        sa.CheckConstraint("dni ~ '^[0-9]{7,9}$'", name=op.f("ck_usuario_dni")),
        schema=I,
    )
    op.create_table(
        "intento_fallido",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dni_hash", sa.String(64), nullable=False),
        sa.Column("ocurrido_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_intento_fallido")),
        schema=I,
    )
    op.create_index("ix_intento_fallido_dni_hash", "intento_fallido", ["dni_hash"], schema=I)
    op.create_table(
        "usuario_prueba",
        sa.Column("dni", sa.String(9), nullable=False),
        sa.Column("clave_hash", sa.String(200), nullable=False),
        sa.Column("nombre", sa.String(80), nullable=False),
        sa.Column("apellido", sa.String(80), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.PrimaryKeyConstraint("dni", name=op.f("pk_usuario_prueba")),
        sa.CheckConstraint("dni ~ '^99[0-9]{6}$'", name=op.f("ck_usuario_prueba_dni")),
        schema=I,
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {I} TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {I}.usuario TO {ROL_APP};
                GRANT SELECT, INSERT ON {I}.intento_fallido TO {ROL_APP};
                GRANT SELECT ON {I}.usuario_prueba TO {ROL_APP};
                REVOKE DELETE ON ALL TABLES IN SCHEMA {I} FROM {ROL_APP};
                REVOKE UPDATE ON {I}.intento_fallido, {I}.usuario_prueba FROM {ROL_APP};
                REVOKE INSERT ON {I}.usuario_prueba FROM {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TABLE {I}.usuario_prueba")
    op.execute(f"DROP TABLE {I}.intento_fallido")
    op.execute(f"DROP TABLE {I}.usuario")
    op.execute(f"DROP SCHEMA IF EXISTS {I}")
