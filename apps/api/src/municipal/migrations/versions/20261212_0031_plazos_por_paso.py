"""Plazos por paso del recorrido (12/12/2026).

- ``flujo_paso.plazo_dias``: días hábiles que tiene la oficina para hacer el paso. Vacío = sin
  plazo (así quedan todos: lo carga Mesa de Entradas). Es lo único que la aplicación puede cambiar
  de un paso ya creado.
- ``expediente.llego_en``: cuándo llegó a la oficina que lo tiene (carátula o recepción del último
  pase). Desde ahí se cuenta el plazo. Se rellena con los datos que ya hay.

Revision ID: 0031_plazos_por_paso
Revises: 0030_firma_integridad
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_plazos_por_paso"
down_revision: str | None = "0030_firma_integridad"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
ROL_APP = "municipal_app"


def upgrade() -> None:
    op.add_column("flujo_paso", sa.Column("plazo_dias", sa.Integer(), nullable=True), schema=E)
    op.create_check_constraint(
        op.f("ck_flujo_paso_plazo_dias"),
        "flujo_paso",
        "plazo_dias IS NULL OR plazo_dias BETWEEN 1 AND 365",
        schema=E,
    )
    op.add_column(
        "expediente", sa.Column("llego_en", sa.DateTime(timezone=True), nullable=True), schema=E
    )
    op.execute(
        f"""
        UPDATE {E}.expediente e SET llego_en = COALESCE(
            (SELECT max(p.recibido_en) FROM {E}.pase p
              WHERE p.expediente_id = e.id AND p.hacia_oficina = e.oficina_actual
                AND p.recibido_en IS NOT NULL AND p.anulado_en IS NULL),
            e.creado_en)
        """
    )
    op.alter_column("expediente", "llego_en", nullable=False, schema=E)
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT UPDATE (plazo_dias) ON {E}.flujo_paso TO {ROL_APP};
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                REVOKE UPDATE (plazo_dias) ON {E}.flujo_paso FROM {ROL_APP};
            END IF;
        END $$;
        """
    )
    op.drop_column("expediente", "llego_en", schema=E)
    op.drop_constraint(op.f("ck_flujo_paso_plazo_dias"), "flujo_paso", schema=E, type_="check")
    op.drop_column("flujo_paso", "plazo_dias", schema=E)
