"""Vínculos contables del libro banco: cada cuenta bancaria, tipo de movimiento y retención con su
cuenta contable (de Contabilidad → Cuentas patrimoniales).

Con ellos la conciliación propone los asientos. Una fila por clave (``banco:<id>``,
``tipo:<tipo>`` o ``retencion:<id>``); sin fila, no hay vínculo. Empieza vacía: el municipio
todavía no cargó su plan de cuentas patrimonial.

Revision ID: 0015_vinculos_contables
Revises: 0014_conciliacion_grupos
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_vinculos_contables"
down_revision: str | None = "0014_conciliacion_grupos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
B = "bancos"


def upgrade() -> None:
    op.create_table(
        "vinculo_contable",
        sa.Column("clave", sa.String(80), nullable=False),
        sa.Column("cuenta_contable_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("clave", name=op.f("pk_vinculo_contable")),
        sa.ForeignKeyConstraint(
            ["cuenta_contable_id"],
            ["contabilidad.cuenta.id"],
            name=op.f("fk_vinculo_contable_cuenta_contable_id_cuenta"),
        ),
        schema=B,
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {B}.vinculo_contable TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.drop_table("vinculo_contable", schema=B)
