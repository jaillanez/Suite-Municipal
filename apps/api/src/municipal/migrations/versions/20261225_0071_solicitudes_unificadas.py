"""Solicitudes repetidas que se unifican en una sola.

La repetida no se borra ni se mueve: apunta a la que queda, y sus papeles e historial se ven desde
ahí. Para volver atrás alcanza con quitar esa referencia.

Revision ID: 0071_solicitudes_unificadas
Revises: 0070_codigo_seguimiento
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0071_solicitudes_unificadas"
down_revision: str | None = "0070_codigo_seguimiento"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

H = "habilitaciones"


def upgrade() -> None:
    op.add_column("solicitud", sa.Column("unificada_en_id", sa.Uuid(), nullable=True), schema=H)
    op.create_foreign_key(
        "fk_solicitud_unificada_en_id_solicitud",
        "solicitud",
        "solicitud",
        ["unificada_en_id"],
        ["id"],
        source_schema=H,
        referent_schema=H,
    )
    op.create_check_constraint(
        "ck_solicitud_unificada_en_otra", "solicitud", "unificada_en_id <> id", schema=H
    )
    op.create_index("ix_solicitud_unificada_en_id", "solicitud", ["unificada_en_id"], schema=H)


def downgrade() -> None:
    op.drop_index("ix_solicitud_unificada_en_id", "solicitud", schema=H)
    op.drop_constraint("ck_solicitud_unificada_en_otra", "solicitud", schema=H, type_="check")
    op.drop_constraint(
        "fk_solicitud_unificada_en_id_solicitud", "solicitud", schema=H, type_="foreignkey"
    )
    op.drop_column("solicitud", "unificada_en_id", schema=H)
