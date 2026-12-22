"""Bancos: lista de diferencias para revisar.

Toda conciliación por canal con ``diferencia`` (libro − banco) queda en una lista hasta que se
revisa. Revisarla crea otro ``bancos.grupo`` que la compensa:

- ``revision``: cómo se resolvió (``conciliada`` con algo suelto, ``cruzada`` entre diferencias o
  pasada al ``libro``). Vacío: no es una revisión, es una conciliación común.
- ``resto``: lo que quedó sin explicar de esa revisión (sigue en la lista).
- ``revisado_en_id``: la revisión que resolvió esta diferencia.
- ``nota``: qué anotó la persona sobre la diferencia.

Las conciliaciones anteriores con diferencia entran solas en la lista: no se modifica ningún dato.

Revision ID: 0059_diferencias_a_revisar
Revises: 0058_comision_por_canal
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0059_diferencias_a_revisar"
down_revision: str | None = "0058_comision_por_canal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"


def upgrade() -> None:
    op.add_column("grupo", sa.Column("revision", sa.String(12), nullable=True), schema=B)
    op.add_column("grupo", sa.Column("resto", sa.Numeric(18, 2), nullable=True), schema=B)
    op.add_column(
        "grupo",
        sa.Column("revisado_en_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema=B,
    )
    op.add_column(
        "grupo",
        sa.Column("nota", sa.String(200), nullable=False, server_default=""),
        schema=B,
    )
    op.create_foreign_key(
        op.f("fk_grupo_revisado_en_id_grupo"),
        "grupo",
        "grupo",
        ["revisado_en_id"],
        ["id"],
        source_schema=B,
        referent_schema=B,
    )
    op.create_index(op.f("ix_grupo_revisado_en_id"), "grupo", ["revisado_en_id"], schema=B)
    op.create_check_constraint(
        op.f("ck_grupo_revision"),
        "grupo",
        "(revision IS NULL AND resto IS NULL) OR (revision IN ('conciliada', 'cruzada', 'libro') "
        "AND resto IS NOT NULL AND diferencia IS NOT NULL AND NOT es_comision)",
        schema=B,
    )


def downgrade() -> None:
    # Volver atrás perdería cómo se resolvió cada diferencia: primero hay que deshacerlas.
    hay = op.get_bind().scalar(
        sa.text(f"SELECT count(*) FROM {B}.grupo WHERE revision IS NOT NULL")
    )
    if hay:
        raise RuntimeError(
            f"Hay {hay} diferencia(s) revisada(s): deshacelas en Tesorería → Diferencias antes de "
            "volver a la versión anterior."
        )
    op.drop_constraint(op.f("ck_grupo_revision"), "grupo", schema=B, type_="check")
    op.drop_index(op.f("ix_grupo_revisado_en_id"), "grupo", schema=B)
    op.drop_constraint(op.f("fk_grupo_revisado_en_id_grupo"), "grupo", schema=B, type_="foreignkey")
    for columna in ("nota", "revisado_en_id", "resto", "revision"):
        op.drop_column("grupo", columna, schema=B)
