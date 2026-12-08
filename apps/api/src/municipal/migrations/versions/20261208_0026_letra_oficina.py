"""Letra de cada oficina para el número de expediente.

La letra del número (la «D» de 8192-D-2026) es la sigla de la oficina donde se inicia el
expediente (dicho por el usuario el 08/12/2026). Se configura por oficina en «Oficinas e
integrantes» y la carátula automática la toma de la oficina iniciadora. De entrada cada oficina
queda con su código como letra (LEG, AUD, CONT, SGOB…), por eso la letra pasa de 3 a 6 letras
(también en el expediente). Si el código tiene números, la letra queda vacía y se carga a mano.

Revision ID: 0026_letra_oficina
Revises: 0025_libro_diario
Create Date: 2026-12-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_letra_oficina"
down_revision: str | None = "0025_libro_diario"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "expediente",
        "letra",
        type_=sa.String(6),
        existing_type=sa.String(3),
        existing_nullable=False,
        schema="expedientes",
    )
    op.add_column("oficina", sa.Column("letra", sa.String(6), nullable=True), schema="expedientes")
    op.create_check_constraint(
        "ck_oficina_letra", "oficina", "letra ~ '^[A-ZÑ]{1,6}$'", schema="expedientes"
    )
    op.execute("UPDATE expedientes.oficina SET letra = codigo WHERE codigo ~ '^[A-ZÑ]{1,6}$'")


def downgrade() -> None:
    op.drop_constraint("ck_oficina_letra", "oficina", schema="expedientes", type_="check")
    op.drop_column("oficina", "letra", schema="expedientes")
    # Solo vuelve si ningún expediente usa una letra de más de 3 (si no, falla y no pierde datos).
    op.alter_column(
        "expediente",
        "letra",
        type_=sa.String(3),
        existing_type=sa.String(6),
        existing_nullable=False,
        schema="expedientes",
    )
