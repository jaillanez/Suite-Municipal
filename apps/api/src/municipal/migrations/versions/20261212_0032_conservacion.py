"""Plazo de conservación de los expedientes archivados (12/12/2026).

- ``tipo_tramite.conservacion_anios``: años que se guarda un expediente del tipo después de
  archivado. Vacío: sin definir (así quedan: lo carga Mesa de Entradas).
- ``configuracion.conservacion_sin_tipo_anios``: lo mismo para los expedientes sin tipo.
- ``expediente.archivado_en``: cuándo se archivó (se rellena con la última actuación de archivo).

Nada se borra: el sistema solo informa hasta cuándo conservar.

Revision ID: 0032_conservacion
Revises: 0031_plazos_por_paso
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_conservacion"
down_revision: str | None = "0031_plazos_por_paso"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
RANGO = "BETWEEN 1 AND 100"


def upgrade() -> None:
    op.add_column(
        "tipo_tramite", sa.Column("conservacion_anios", sa.Integer(), nullable=True), schema=E
    )
    op.create_check_constraint(
        op.f("ck_tipo_tramite_conservacion_anios"),
        "tipo_tramite",
        f"conservacion_anios IS NULL OR conservacion_anios {RANGO}",
        schema=E,
    )
    op.add_column(
        "configuracion",
        sa.Column("conservacion_sin_tipo_anios", sa.Integer(), nullable=True),
        schema=E,
    )
    op.create_check_constraint(
        op.f("ck_configuracion_conservacion_sin_tipo_anios"),
        "configuracion",
        f"conservacion_sin_tipo_anios IS NULL OR conservacion_sin_tipo_anios {RANGO}",
        schema=E,
    )
    op.add_column(
        "expediente",
        sa.Column("archivado_en", sa.DateTime(timezone=True), nullable=True),
        schema=E,
    )
    op.execute(
        f"""
        UPDATE {E}.expediente e SET archivado_en = (
            SELECT max(a.creada_en) FROM {E}.actuacion a
             WHERE a.expediente_id = e.id AND a.tipo = 'archivo')
         WHERE e.estado = 'archivado'
        """
    )


def downgrade() -> None:
    op.drop_column("expediente", "archivado_en", schema=E)
    op.drop_constraint(
        op.f("ck_configuracion_conservacion_sin_tipo_anios"),
        "configuracion",
        schema=E,
        type_="check",
    )
    op.drop_column("configuracion", "conservacion_sin_tipo_anios", schema=E)
    op.drop_constraint(
        op.f("ck_tipo_tramite_conservacion_anios"), "tipo_tramite", schema=E, type_="check"
    )
    op.drop_column("tipo_tramite", "conservacion_anios", schema=E)
