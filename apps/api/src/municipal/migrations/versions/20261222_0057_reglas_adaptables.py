"""Compras: la norma de cada valor y si lo que no se cumple impide adjudicar.

- ``compras.tipo_regla.norma``: de dónde sale cada valor, escrito por quien lo carga.
- ``compras.tipo_regla.impide_adjudicar``: si es falso, adjudicar sin cumplir algo pide un motivo,
  como hasta ahora. Los valores ya cargados quedan así.

Revision ID: 0057_reglas_adaptables
Revises: 0056_compras_informes
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057_reglas_adaptables"
down_revision: str | None = "0056_compras_informes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "compras"


def upgrade() -> None:
    op.add_column(
        "tipo_regla",
        sa.Column("norma", sa.String(120), nullable=False, server_default=""),
        schema=C,
    )
    op.add_column(
        "tipo_regla",
        sa.Column("impide_adjudicar", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=C,
    )
    op.alter_column("tipo_regla", "norma", server_default=None, schema=C)
    op.alter_column("tipo_regla", "impide_adjudicar", server_default=None, schema=C)


def downgrade() -> None:
    op.drop_column("tipo_regla", "impide_adjudicar", schema=C)
    op.drop_column("tipo_regla", "norma", schema=C)
