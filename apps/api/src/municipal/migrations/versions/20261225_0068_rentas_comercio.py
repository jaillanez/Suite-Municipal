"""Rentas y Comercio comparten el registro de contribuyentes: qué puede hacer Comercio.

- ``comercio_carga``: carga y modifica contribuyentes y comercios. Arranca en sí.
- ``comercio_ve_deuda``: ve cuotas, planes, liquidaciones y pagos. Arranca en no.

Revision ID: 0068_rentas_comercio
Revises: 0067_rentas_registro
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0068_rentas_comercio"
down_revision: str | None = "0067_rentas_registro"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for columna, inicial in (("comercio_carga", sa.true()), ("comercio_ve_deuda", sa.false())):
        op.add_column(
            "configuracion",
            sa.Column(columna, sa.Boolean(), nullable=False, server_default=inicial),
            schema="rentas",
        )


def downgrade() -> None:
    op.drop_column("configuracion", "comercio_ve_deuda", schema="rentas")
    op.drop_column("configuracion", "comercio_carga", schema="rentas")
