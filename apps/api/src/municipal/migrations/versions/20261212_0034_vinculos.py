"""Vincular y agregar expedientes (12/12/2026).

- ``expediente_vinculo``: dos expedientes relacionados. Clase «vinculo» (solo informa la
  relación; cada uno sigue su camino) o «agregado» (el segundo se une al primero: deja de circular
  y sus fojas pasan a contarse en el principal). Quitar un vínculo no borra la fila: se anota
  quién y cuándo.
- ``expediente.agregado_a``: el expediente principal al que se agregó.
- Estado nuevo del expediente «agregado» y actuaciones «agregacion» y «separacion» (desagregación).

Revision ID: 0034_vinculos
Revises: 0033_reservados
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0034_vinculos"
down_revision: str | None = "0033_reservados"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)
ESTADOS_VIEJOS = "'en_oficina', 'en_pase', 'archivado'"
ESTADOS_NUEVOS = ESTADOS_VIEJOS + ", 'agregado'"
TIPOS_VIEJOS = "'nota', 'pase', 'archivo', 'desarchivo', 'aprobacion', 'devolucion'"
TIPOS_NUEVOS = TIPOS_VIEJOS + ", 'agregacion', 'separacion'"


def _cambiar_checks(estados: str, tipos: str) -> None:
    op.drop_constraint(op.f("ck_expediente_estado"), "expediente", schema=E, type_="check")
    op.create_check_constraint(
        op.f("ck_expediente_estado"), "expediente", f"estado IN ({estados})", schema=E
    )
    op.drop_constraint(op.f("ck_actuacion_tipo"), "actuacion", schema=E, type_="check")
    op.create_check_constraint(
        op.f("ck_actuacion_tipo"), "actuacion", f"tipo IN ({tipos})", schema=E
    )


def upgrade() -> None:
    op.create_table(
        "expediente_vinculo",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "expediente_id", UUID(as_uuid=True), sa.ForeignKey(f"{E}.expediente.id"), nullable=False
        ),
        sa.Column(
            "vinculado_id", UUID(as_uuid=True), sa.ForeignKey(f"{E}.expediente.id"), nullable=False
        ),
        sa.Column("clase", sa.String(10), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("quitado_en", TS, nullable=True),
        sa.Column("quitado_por", sa.String(120), nullable=True),
        sa.Column("motivo_quitado", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "clase IN ('vinculo', 'agregado')", name=op.f("ck_expediente_vinculo_clase")
        ),
        sa.CheckConstraint(
            "expediente_id <> vinculado_id", name=op.f("ck_expediente_vinculo_distintos")
        ),
        schema=E,
    )
    # Un solo vínculo vigente por par de expedientes (en cualquier orden).
    op.execute(
        f"CREATE UNIQUE INDEX uq_expediente_vinculo_par ON {E}.expediente_vinculo "
        "(LEAST(expediente_id, vinculado_id), GREATEST(expediente_id, vinculado_id)) "
        "WHERE quitado_en IS NULL"
    )
    op.create_index(
        "ix_expediente_vinculo_vinculado", "expediente_vinculo", ["vinculado_id"], schema=E
    )
    op.create_index(
        "ix_expediente_vinculo_expediente", "expediente_vinculo", ["expediente_id"], schema=E
    )
    op.add_column(
        "expediente",
        sa.Column(
            "agregado_a", UUID(as_uuid=True), sa.ForeignKey(f"{E}.expediente.id"), nullable=True
        ),
        schema=E,
    )
    _cambiar_checks(ESTADOS_NUEVOS, TIPOS_NUEVOS)
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {E}.expediente_vinculo TO {ROL_APP};
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    # Los agregados vuelven a quedar en la oficina del principal; las actuaciones de agregación
    # pasan a ser actuaciones comunes (no se pueden borrar fojas).
    op.execute(
        f"""
        UPDATE {E}.expediente b SET estado = 'en_oficina', oficina_actual = a.oficina_actual
          FROM {E}.expediente a WHERE b.agregado_a = a.id AND b.estado = 'agregado'
        """
    )
    op.execute(
        f"UPDATE {E}.actuacion SET tipo = 'nota' WHERE tipo IN ('agregacion', 'separacion')"
    )
    _cambiar_checks(ESTADOS_VIEJOS, TIPOS_VIEJOS)
    op.drop_column("expediente", "agregado_a", schema=E)
    op.drop_table("expediente_vinculo", schema=E)
