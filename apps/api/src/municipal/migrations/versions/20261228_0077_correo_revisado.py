"""Mi cuenta no muestra las solicitudes cuyo correo figura con más de un DNI, hasta que Comercio las
revisa.

Revision ID: 0077_correo_revisado
Revises: 0076_ddjj_abre_ya
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0077_correo_revisado"
down_revision: str | None = "0076_ddjj_abre_ya"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "solicitud",
        sa.Column("correo_revisado", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema="habilitaciones",
    )


def downgrade() -> None:
    op.drop_column("solicitud", "correo_revisado", schema="habilitaciones")
