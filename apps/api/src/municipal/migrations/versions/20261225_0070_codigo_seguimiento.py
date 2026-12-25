"""El código de seguimiento del sitio de Comercio (SOL-XXXX-XXXX) no se pierde.

El enlace que 1908 manda por correo se renueva cuando faltan papeles. El código que la persona ya
anotó tiene que seguir abriendo su trámite: se guarda aparte, como huella, con su vencimiento.

Revision ID: 0070_codigo_seguimiento
Revises: 0069_comercio_inspecciones
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0070_codigo_seguimiento"
down_revision: str | None = "0069_comercio_inspecciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

H = "habilitaciones"


def upgrade() -> None:
    op.add_column("solicitud", sa.Column("codigo_hash", sa.String(64), nullable=True), schema=H)
    op.add_column(
        "solicitud",
        sa.Column("codigo_vence_en", sa.DateTime(timezone=True), nullable=True),
        schema=H,
    )
    op.create_unique_constraint("uq_solicitud_codigo_hash", "solicitud", ["codigo_hash"], schema=H)


def downgrade() -> None:
    op.drop_constraint("uq_solicitud_codigo_hash", "solicitud", schema=H)
    op.drop_column("solicitud", "codigo_vence_en", schema=H)
    op.drop_column("solicitud", "codigo_hash", schema=H)
