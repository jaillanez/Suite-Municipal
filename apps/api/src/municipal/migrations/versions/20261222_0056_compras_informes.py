"""Compras: datos que necesitan los informes.

- ``compras.configuracion.aviso_suba_pct``: a partir de qué suba se avisa que un precio superó al
  último pagado (solo informa).
- ``gasto.orden_compra.entregar_antes``: fecha límite de entrega. Sin ella no se puede decir si un
  proveedor entregó a tiempo; las órdenes que ya existen quedan sin fecha y no se miden.

Revision ID: 0056_compras_informes
Revises: 0055_tipos_contratacion
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056_compras_informes"
down_revision: str | None = "0055_tipos_contratacion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "compras"


def upgrade() -> None:
    op.add_column("configuracion", sa.Column("aviso_suba_pct", sa.Integer()), schema=C)
    op.create_check_constraint(
        op.f("ck_configuracion_aviso_suba_pct"),
        "configuracion",
        "aviso_suba_pct BETWEEN 1 AND 1000",
        schema=C,
    )
    # Es un aviso, no un control: arranca en 20 % y se cambia o se apaga en Configuración.
    op.execute(f"UPDATE {C}.configuracion SET aviso_suba_pct = 20")
    op.add_column("orden_compra", sa.Column("entregar_antes", sa.Date()), schema="gasto")


def downgrade() -> None:
    op.drop_column("orden_compra", "entregar_antes", schema="gasto")
    op.drop_constraint(
        op.f("ck_configuracion_aviso_suba_pct"), "configuracion", schema=C, type_="check"
    )
    op.drop_column("configuracion", "aviso_suba_pct", schema=C)
