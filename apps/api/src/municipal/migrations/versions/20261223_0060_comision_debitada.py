"""Bancos: porcentajes de la comisión que el banco debita aparte.

- ``bancos.canal.tasas_comision``: porcentajes (sin IVA) de la comisión que se debita en otro
  renglón, separados por punto y coma. Sirven para mostrar cada comisión junto a su depósito.
  Vacío = no se controla. Solo para los canales que acreditan el total.
- Plus Pago (1,15 y 2,15) y Rentas (4) llevan los comprobados contra los resúmenes del Banco San
  Juan de enero a noviembre de 2026.

Revision ID: 0060_comision_debitada
Revises: 0059_diferencias_a_revisar
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060_comision_debitada"
down_revision: str | None = "0059_diferencias_a_revisar"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
TASAS = {
    "Plus Pago (botón de pago)": "1,15; 2,15",
    "Recaudación Banco San Juan (Rentas)": "4",
}


def upgrade() -> None:
    op.add_column(
        "canal",
        sa.Column("tasas_comision", sa.String(60), nullable=False, server_default=""),
        schema=B,
    )
    op.create_check_constraint(
        op.f("ck_canal_tasas_comision"),
        "canal",
        "tasas_comision = '' OR acredita = 'bruto'",
        schema=B,
    )
    for nombre, tasas in TASAS.items():
        op.execute(
            sa.text(
                f"UPDATE {B}.canal SET tasas_comision = :t WHERE nombre = :n "
                "AND acredita = 'bruto' AND frases_comision <> ''"
            ).bindparams(t=tasas, n=nombre)
        )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_canal_tasas_comision"), "canal", schema=B, type_="check")
    op.drop_column("canal", "tasas_comision", schema=B)
