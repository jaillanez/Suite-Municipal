"""Bancos: cobros armados con varios depósitos, anulaciones del libro y cobros cargados dos veces.

- ``bancos.grupo.especie``: ``anulacion`` (dos movimientos del libro que se anulan entre sí),
  ``cobro`` (un cobro del libro con sus depósitos) o ``repetido`` (un cobro cargado dos veces, que
  queda en Diferencias). Vacío: una conciliación común; las existentes no cambian.
- ``bancos.grupo.cobro_id``: los depósitos de un cobro pueden ser de distintos períodos. Hay un
  grupo en cada período, y todos llevan el del cobro.
- ``bancos.deposito_anterior``: depósitos anteriores al comienzo del libro, para armar los cobros
  que el libro cargó después.

Revision ID: 0061_cobros_armados
Revises: 0060_comision_debitada
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0061_cobros_armados"
down_revision: str | None = "0060_comision_debitada"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("grupo", sa.Column("especie", sa.String(12), nullable=True), schema=B)
    op.add_column("grupo", sa.Column("cobro_id", UUID, nullable=True), schema=B)
    op.create_foreign_key(
        op.f("fk_grupo_cobro_id_grupo"),
        "grupo",
        "grupo",
        ["cobro_id"],
        ["id"],
        source_schema=B,
        referent_schema=B,
    )
    op.create_index(op.f("ix_grupo_cobro_id"), "grupo", ["cobro_id"], schema=B)
    op.create_check_constraint(
        op.f("ck_grupo_especie"),
        "grupo",
        "(especie IS NULL AND cobro_id IS NULL) OR (revision IS NULL AND NOT es_comision AND ("
        "(especie = 'anulacion' AND cobro_id IS NULL AND diferencia IS NULL) OR "
        "(especie = 'cobro' AND cobro_id IS NOT NULL AND diferencia IS NOT NULL) OR "
        "(especie = 'repetido' AND cobro_id IS NULL AND diferencia IS NOT NULL)))",
        schema=B,
    )
    op.create_table(
        "deposito_anterior",
        sa.Column("id", UUID, nullable=False),
        sa.Column("cuenta_id", UUID, nullable=False),
        sa.Column("canal_id", UUID, nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("concepto", sa.String(200), nullable=False),
        sa.Column("comprobante", sa.String(40), nullable=False),
        sa.Column("importe", sa.Numeric(18, 2), nullable=False),
        sa.Column("grupo_id", UUID, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deposito_anterior")),
        sa.ForeignKeyConstraint(
            ["cuenta_id"], ["tesoreria.cuenta.id"], name=op.f("fk_deposito_anterior_cuenta_id")
        ),
        sa.ForeignKeyConstraint(
            ["canal_id"], [f"{B}.canal.id"], name=op.f("fk_deposito_anterior_canal_id")
        ),
        sa.ForeignKeyConstraint(
            ["grupo_id"], [f"{B}.grupo.id"], name=op.f("fk_deposito_anterior_grupo_id")
        ),
        sa.CheckConstraint("importe > 0", name=op.f("ck_deposito_anterior_importe")),
        schema=B,
    )
    op.create_index(
        op.f("ix_deposito_anterior_cuenta_id"), "deposito_anterior", ["cuenta_id"], schema=B
    )
    op.create_index(
        op.f("ix_deposito_anterior_grupo_id"), "deposito_anterior", ["grupo_id"], schema=B
    )


def downgrade() -> None:
    # Volver atrás dejaría conciliaciones que la versión anterior no entiende.
    hay = op.get_bind().scalar(sa.text(f"SELECT count(*) FROM {B}.grupo WHERE especie IS NOT NULL"))
    if hay:
        raise RuntimeError(
            f"Hay {hay} conciliación(es) de cobros armados, anulaciones o cobros repetidos: "
            "deshacelas en Tesorería → Conciliaciones antes de volver a la versión anterior."
        )
    op.drop_table("deposito_anterior", schema=B)
    op.drop_constraint(op.f("ck_grupo_especie"), "grupo", schema=B, type_="check")
    op.drop_index(op.f("ix_grupo_cobro_id"), "grupo", schema=B)
    op.drop_constraint(op.f("fk_grupo_cobro_id_grupo"), "grupo", schema=B, type_="foreignkey")
    op.drop_column("grupo", "cobro_id", schema=B)
    op.drop_column("grupo", "especie", schema=B)
