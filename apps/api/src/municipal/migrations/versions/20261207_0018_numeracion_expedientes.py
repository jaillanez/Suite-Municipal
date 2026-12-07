"""Numeración automática de expedientes: correlativa por año, desde 1 cada 1 de enero.

Pedido del municipio (07/12/2026): el número ya no lo tipea Mesa de Entradas; lo da el sistema
al registrar la carátula. Un contador por año (fila bloqueada con SELECT … FOR UPDATE durante la
transacción) garantiza que dos personas que registran a la vez reciban números distintos y que
un registro que falla no deje un hueco. Los expedientes que ya venían con número del sistema
anterior se siguen cargando a mano y quedan marcados (`numero_automatico = false`).

Revision ID: 0018_numeracion_expedientes
Revises: 0017_vinculos_partidas
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_numeracion_expedientes"
down_revision: str | None = "0017_vinculos_partidas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
ROL_APP = "municipal_app"


def upgrade() -> None:
    op.create_table(
        "numerador",
        sa.Column("anio", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("anio", name=op.f("pk_numerador")),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_numerador_ultimo")),
        schema=E,
    )
    # Lo registrado hasta hoy se tipeó a mano (número del sistema de escritorio).
    op.add_column(
        "expediente",
        sa.Column("numero_automatico", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=E,
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {E}.numerador TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.drop_column("expediente", "numero_automatico", schema=E)
    op.drop_table("numerador", schema=E)
