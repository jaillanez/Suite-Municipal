"""Configuración: parámetros administrables del sistema.

Revision ID: 0002_configuracion
Revises: 0001_auditoria
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_configuracion"
down_revision: str | None = "0001_auditoria"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS configuracion")
    op.create_table(
        "parametro",
        sa.Column("clave", sa.String(length=80), nullable=False),
        sa.Column("valor", sa.Text(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizado_por", sa.String(length=120), nullable=False),
        sa.PrimaryKeyConstraint("clave", name=op.f("pk_parametro")),
        schema="configuracion",
    )
    # Valores iniciales confirmados: municipio de Rivadavia, provincia de San Juan.
    op.execute(
        """
        INSERT INTO configuracion.parametro (clave, valor, actualizado_en, actualizado_por)
        VALUES ('municipio_nombre', 'Rivadavia', now(), 'migración inicial'),
               ('municipio_provincia', 'San Juan', now(), 'migración inicial')
        """
    )
    # La app lee y modifica valores; no crea ni borra parámetros.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA configuracion TO {ROL_APP};
                REVOKE ALL ON configuracion.parametro FROM {ROL_APP};
                GRANT SELECT, UPDATE ON configuracion.parametro TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE configuracion.parametro")
    op.execute("DROP SCHEMA configuracion")
