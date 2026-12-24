"""Caja: importe fijo de la boleta para reconocer los sellados (24/12/2026).

- ``caja.concepto.importe_boleta``: importe fijo de una boleta de un solo vencimiento (por
  ejemplo, los gastos sellados por emisión de certificaciones, de $ 1.300). El código de tributo
  de esas boletas es el mismo de la Contribución sobre Inmuebles (03), así que al leer una boleta
  de un solo vencimiento con ese importe se propone este concepto. Vacío en los existentes.

Revision ID: 0062_concepto_importe_boleta
Revises: 0061_cobros_armados
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0062_concepto_importe_boleta"
down_revision: str | None = "0061_cobros_armados"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "caja"


def upgrade() -> None:
    op.add_column(
        "concepto", sa.Column("importe_boleta", sa.Numeric(18, 2), nullable=True), schema=C
    )
    op.create_unique_constraint(
        op.f("uq_concepto_importe_boleta"), "concepto", ["importe_boleta"], schema=C
    )
    op.create_check_constraint(
        op.f("ck_concepto_importe_boleta"),
        "concepto",
        "importe_boleta IS NULL OR importe_boleta > 0",
        schema=C,
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_concepto_importe_boleta"), "concepto", schema=C, type_="check")
    op.drop_constraint(op.f("uq_concepto_importe_boleta"), "concepto", schema=C, type_="unique")
    op.drop_column("concepto", "importe_boleta", schema=C)
