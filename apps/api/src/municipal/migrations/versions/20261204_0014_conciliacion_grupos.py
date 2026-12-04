"""Conciliación en grupos: un renglón del banco con varios movimientos del libro, o al revés.

Hasta ahora cada renglón conciliaba con un solo movimiento (`renglon.movimiento_id`). Ahora la
conciliación es un **grupo**: uno o más renglones con uno o más movimientos (nunca varios de los
dos lados a la vez) que suman lo mismo. Por ejemplo, un depósito de caja que el banco acredita
en dos renglones (el efectivo y un cheque de otro banco), o varios pagos que el banco debita en
un solo renglón. Renglón y movimiento llevan `grupo_id`; cada uno está en un grupo como mucho.

Los pares que ya existían pasan a ser grupos de uno con uno, con los mismos datos.

Revision ID: 0014_conciliacion_grupos
Revises: 0013_caja
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_conciliacion_grupos"
down_revision: str | None = "0013_caja"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
B = "bancos"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "grupo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("extracto_id", UUID, nullable=False),
        sa.Column("automatico", sa.Boolean(), nullable=False),
        sa.Column("conciliado_por", sa.String(120), nullable=False),
        sa.Column("conciliado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_grupo")),
        sa.ForeignKeyConstraint(
            ["extracto_id"], [f"{B}.extracto.id"], name=op.f("fk_grupo_extracto_id_extracto")
        ),
        schema=B,
    )
    op.create_index("ix_grupo_extracto", "grupo", ["extracto_id"], schema=B)
    for tabla in ("renglon", "movimiento"):
        op.add_column(tabla, sa.Column("grupo_id", UUID, nullable=True), schema=B)
        op.create_foreign_key(
            op.f(f"fk_{tabla}_grupo_id_grupo"),
            tabla,
            "grupo",
            ["grupo_id"],
            ["id"],
            source_schema=B,
            referent_schema=B,
        )
        op.create_index(f"ix_{tabla}_grupo", tabla, ["grupo_id"], schema=B)

    # Cada par existente pasa a ser un grupo (se reutiliza el id del renglón).
    op.execute(
        f"""
        INSERT INTO {B}.grupo (id, extracto_id, automatico, conciliado_por, conciliado_en)
        SELECT r.id, r.extracto_id, r.automatico, coalesce(r.conciliado_por, ''),
            coalesce(r.conciliado_en, now())
        FROM {B}.renglon r WHERE r.movimiento_id IS NOT NULL
        """
    )
    op.execute(
        f"""
        UPDATE {B}.movimiento m SET grupo_id = r.id
        FROM {B}.renglon r WHERE r.movimiento_id = m.id
        """
    )
    op.execute(f"UPDATE {B}.renglon SET grupo_id = id WHERE movimiento_id IS NOT NULL")

    op.drop_index("uq_renglon_movimiento", table_name="renglon", schema=B)
    op.drop_constraint(op.f("fk_renglon_movimiento_id_movimiento"), "renglon", schema=B)
    for columna in ("movimiento_id", "automatico", "conciliado_por", "conciliado_en"):
        op.drop_column("renglon", columna, schema=B)

    # Los grupos se deshacen (desconciliar): se borran.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, DELETE ON {B}.grupo TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.add_column("renglon", sa.Column("movimiento_id", UUID, nullable=True), schema=B)
    op.add_column(
        "renglon",
        sa.Column("automatico", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=B,
    )
    op.alter_column("renglon", "automatico", server_default=None, schema=B)
    op.add_column("renglon", sa.Column("conciliado_por", sa.String(120)), schema=B)
    op.add_column("renglon", sa.Column("conciliado_en", TS), schema=B)
    # Solo los grupos de uno con uno vuelven a ser pares; los de varios quedan sin conciliar
    # (el esquema anterior no los puede representar).
    op.execute(
        f"""
        UPDATE {B}.renglon r
        SET movimiento_id = m.id, automatico = g.automatico, conciliado_por = g.conciliado_por,
            conciliado_en = g.conciliado_en
        FROM {B}.grupo g, {B}.movimiento m
        WHERE r.grupo_id = g.id AND m.grupo_id = g.id
          AND (SELECT count(*) FROM {B}.renglon x WHERE x.grupo_id = g.id) = 1
          AND (SELECT count(*) FROM {B}.movimiento x WHERE x.grupo_id = g.id) = 1
        """
    )
    op.create_foreign_key(
        op.f("fk_renglon_movimiento_id_movimiento"),
        "renglon",
        "movimiento",
        ["movimiento_id"],
        ["id"],
        source_schema=B,
        referent_schema=B,
    )
    op.create_index(
        "uq_renglon_movimiento",
        "renglon",
        ["movimiento_id"],
        unique=True,
        schema=B,
        postgresql_where=sa.text("movimiento_id IS NOT NULL"),
    )
    for tabla in ("renglon", "movimiento"):
        op.drop_index(f"ix_{tabla}_grupo", table_name=tabla, schema=B)
        op.drop_constraint(op.f(f"fk_{tabla}_grupo_id_grupo"), tabla, schema=B)
        op.drop_column(tabla, "grupo_id", schema=B)
    op.drop_index("ix_grupo_extracto", table_name="grupo", schema=B)
    op.drop_table("grupo", schema=B)
