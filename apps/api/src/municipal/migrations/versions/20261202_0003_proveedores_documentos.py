"""Proveedores: documentación exigida para la inscripción (configurable).

Revision ID: 0003_proveedores_documentos
Revises: 0002_configuracion
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_proveedores_documentos"
down_revision: str | None = "0002_configuracion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS proveedores")
    op.create_table(
        "documento_requerido",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=False, server_default=""),
        sa.Column("obligatorio", sa.Boolean(), nullable=False),
        sa.Column("exige_vencimiento", sa.Boolean(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizado_por", sa.String(length=120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documento_requerido")),
        schema="proveedores",
    )
    # Dos documentos no pueden llamarse igual, sin importar mayúsculas.
    op.create_index(
        "uq_documento_requerido_nombre",
        "documento_requerido",
        [sa.text("lower(nombre)")],
        unique=True,
        schema="proveedores",
    )
    # Sin datos iniciales: la lista la define el municipio desde Configuración.
    # La app lee, crea y modifica; no borra (se desactiva).
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA proveedores TO {ROL_APP};
                REVOKE ALL ON proveedores.documento_requerido FROM {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON proveedores.documento_requerido TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE proveedores.documento_requerido")
    op.execute("DROP SCHEMA proveedores")
