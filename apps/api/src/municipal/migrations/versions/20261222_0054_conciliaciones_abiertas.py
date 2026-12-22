"""Bancos: varias conciliaciones abiertas por cuenta.

Se quita el índice que permitía una sola conciliación abierta por cuenta. Que los períodos no se
superpongan y se cierren en orden lo controla la aplicación, con la cuenta bloqueada.

Para volver atrás, cada cuenta tiene que tener como mucho una conciliación abierta: si hay más, el
``downgrade`` falla sin cambiar nada (no se borra ninguna).

Revision ID: 0054_conciliaciones_abiertas
Revises: 0053_orden_compra
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054_conciliaciones_abiertas"
down_revision: str | None = "0053_orden_compra"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("uq_extracto_abierto_por_cuenta", table_name="extracto", schema="bancos")


def downgrade() -> None:
    op.create_index(
        "uq_extracto_abierto_por_cuenta",
        "extracto",
        ["cuenta_id"],
        unique=True,
        schema="bancos",
        postgresql_where=sa.text("NOT cerrado"),
    )
