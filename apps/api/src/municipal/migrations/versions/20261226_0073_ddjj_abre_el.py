"""Desde qué día se puede presentar por internet la declaración jurada de los comercios.

Revision ID: 0073_ddjj_abre_el
Revises: 0072_declaraciones
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0073_ddjj_abre_el"
down_revision: str | None = "0072_declaraciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "declaraciones"


def upgrade() -> None:
    op.add_column("ejercicio", sa.Column("abre_el", sa.Date(), nullable=True), schema=E)
    # Declara la facturación de diciembre: se puede desde el primer día del año.
    op.execute(f"UPDATE {E}.ejercicio SET abre_el = make_date(anio, 1, 1)")
    # El 2027 abre solo el 01/01/2027 (pedido del municipio, 26/12/2026). Con el portal apagado no
    # se ve nada; Comercio lo cambia en su configuración.
    op.execute(f"UPDATE {E}.ejercicio SET abierta = true WHERE anio = 2027")
    op.alter_column("ejercicio", "abre_el", nullable=False, schema=E)


def downgrade() -> None:
    # Sin la fecha, quedaría abierta antes de tiempo.
    op.execute(f"UPDATE {E}.ejercicio SET abierta = false WHERE anio = 2027")
    op.drop_column("ejercicio", "abre_el", schema=E)
