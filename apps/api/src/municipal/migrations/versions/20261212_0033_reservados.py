"""Expedientes reservados (12/12/2026).

Un expediente reservado solo lo ven Mesa de Entradas y las oficinas por las que pasó (no quien
consulta todo, como un administrador), y el asistente de IA no lo procesa. Lo marca y desmarca
Mesa de Entradas con un motivo, que queda en la auditoría.

Revision ID: 0033_reservados
Revises: 0032_conservacion
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033_reservados"
down_revision: str | None = "0032_conservacion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"


def upgrade() -> None:
    op.add_column(
        "expediente",
        sa.Column("reservado", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=E,
    )
    op.add_column("expediente", sa.Column("reservado_motivo", sa.Text(), nullable=True), schema=E)
    op.add_column("expediente", sa.Column("reservado_por", sa.String(120), nullable=True), schema=E)
    op.add_column(
        "expediente",
        sa.Column("reservado_en", sa.DateTime(timezone=True), nullable=True),
        schema=E,
    )


def downgrade() -> None:
    for columna in ("reservado_en", "reservado_por", "reservado_motivo", "reservado"):
        op.drop_column("expediente", columna, schema=E)
