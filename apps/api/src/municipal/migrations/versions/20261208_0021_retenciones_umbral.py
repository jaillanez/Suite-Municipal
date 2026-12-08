"""Retenciones: cálculo pago por pago, base mínima por pago y umbral mensual (08/12/2026).

Ingresos Brutos de San Juan (Res. 1460-DGR-2002, art. 8 según Res. 992-DGR-2020) retiene sobre
cada pago, solo si el pago alcanza una base mínima (1.700 unidades tributarias), sin acumular el
mes. El SUSS de investigación y seguridad (RG 1769) retiene solo cuando lo pagado en el mes supera
un umbral. Cada regla (y cada retención practicada, como copia) suma:

- `acumula`: verdadero (como hasta ahora, Ganancias) o falso (pago por pago);
- `base_minima`: por pago; si la base del pago no la alcanza, no se retiene;
- `umbral_mensual`: si lo pagado en el mes no lo supera, no se retiene.

Las reglas existentes quedan como estaban (acumula, sin base mínima ni umbral).

Revision ID: 0021_retenciones_umbral
Revises: 0020_retenciones_reglas
Create Date: 2026-12-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_retenciones_umbral"
down_revision: str | None = "0020_retenciones_reglas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESQUEMA = "tesoreria"
IMPORTE = sa.Numeric(18, 2)


def upgrade() -> None:
    for tabla in ("retencion_regla", "retencion"):
        op.add_column(
            tabla,
            sa.Column("acumula", sa.Boolean, nullable=False, server_default=sa.true()),
            schema=ESQUEMA,
        )
        op.add_column(
            tabla,
            sa.Column("base_minima", IMPORTE, nullable=False, server_default="0"),
            schema=ESQUEMA,
        )
        op.add_column(
            tabla,
            sa.Column("umbral_mensual", IMPORTE, nullable=False, server_default="0"),
            schema=ESQUEMA,
        )
    op.create_check_constraint(
        op.f("ck_retencion_regla_umbral"),
        "retencion_regla",
        "base_minima >= 0 AND umbral_mensual >= 0",
        schema=ESQUEMA,
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_retencion_regla_umbral"), "retencion_regla", schema=ESQUEMA)
    for tabla in ("retencion", "retencion_regla"):
        for columna in ("umbral_mensual", "base_minima", "acumula"):
            op.drop_column(tabla, columna, schema=ESQUEMA)
