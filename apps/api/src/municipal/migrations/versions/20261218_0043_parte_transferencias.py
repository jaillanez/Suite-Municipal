"""Parte de Tesorería: transferencias y QR del día por ramo (18/12/2026).

- ``bancos.parte``: un parte por día, cuenta y medio (transferencia o QR).
- ``bancos.parte_ramo``: el importe de cada ramo (Inmuebles, Comercio, Varios) según el parte.
- ``bancos.parte_movimiento``: los créditos del libro banco confirmados en cada parte (uno solo
  por crédito).
- ``contabilidad.asiento``: origen nuevo «parte» para pasar al diario el asiento de cada parte.

Ver `bancos/domain/parte.py`.

Revision ID: 0043_parte_transferencias
Revises: 0042_colectores
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0043_parte_transferencias"
down_revision: str | None = "0042_colectores"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
C = "contabilidad"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
ORIGENES_ASIENTO = ("manual", "banco", "contraasiento", "tarjeta", "colector")


def _origenes(valores: tuple[str, ...]) -> None:
    lista = ", ".join(f"'{v}'" for v in valores)
    op.drop_constraint(op.f("ck_asiento_origen"), "asiento", schema=C, type_="check")
    op.create_check_constraint(
        op.f("ck_asiento_origen"), "asiento", f"origen IN ({lista})", schema=C
    )


def upgrade() -> None:
    op.create_table(
        "parte",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("fecha", sa.Date, nullable=False),
        sa.Column(
            "cuenta_id", UUID(as_uuid=True), sa.ForeignKey("tesoreria.cuenta.id"), nullable=False
        ),
        sa.Column("medio", sa.String(20), nullable=False),
        sa.Column("detalle", sa.String(200), nullable=False, server_default=""),
        sa.Column("anulado", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("motivo_anulacion", sa.Text, nullable=False, server_default=""),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.CheckConstraint("medio IN ('transferencia', 'qr')", name=op.f("ck_parte_medio")),
        schema=B,
    )
    op.create_index("ix_parte_fecha", "parte", ["fecha"], schema=B)
    op.create_index(
        "ux_parte_vigente",
        "parte",
        ["fecha", "cuenta_id", "medio"],
        unique=True,
        schema=B,
        postgresql_where=sa.text("NOT anulado"),
    )
    op.create_table(
        "parte_ramo",
        sa.Column("parte_id", UUID(as_uuid=True), sa.ForeignKey(f"{B}.parte.id"), primary_key=True),
        sa.Column("ramo", sa.String(20), primary_key=True),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.CheckConstraint(
            "ramo IN ('inmuebles', 'comercio', 'varios')", name=op.f("ck_parte_ramo_ramo")
        ),
        sa.CheckConstraint("importe > 0", name=op.f("ck_parte_ramo_importe")),
        schema=B,
    )
    op.create_table(
        "parte_movimiento",
        sa.Column(
            "movimiento_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{B}.movimiento.id"),
            primary_key=True,
        ),
        sa.Column("parte_id", UUID(as_uuid=True), sa.ForeignKey(f"{B}.parte.id"), nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        schema=B,
    )
    op.create_index("ix_parte_movimiento_parte", "parte_movimiento", ["parte_id"], schema=B)
    op.add_column(
        "asiento",
        sa.Column("parte_id", UUID(as_uuid=True), sa.ForeignKey(f"{B}.parte.id"), nullable=True),
        schema=C,
    )
    _origenes((*ORIGENES_ASIENTO, "parte"))
    op.create_check_constraint(
        op.f("ck_asiento_parte"), "asiento", "(origen = 'parte') = (parte_id IS NOT NULL)", schema=C
    )
    op.create_index(
        "uq_asiento_parte_vigente",
        "asiento",
        ["parte_id"],
        unique=True,
        schema=C,
        postgresql_where=sa.text("parte_id IS NOT NULL AND NOT anulado"),
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {B}.parte TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {B}.parte_ramo TO {ROL_APP};
                GRANT SELECT, INSERT, DELETE ON {B}.parte_movimiento TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM {B}.parte) THEN
                RAISE EXCEPTION 'Hay partes cargados: revisarlos a mano antes de volver atrás.';
            END IF;
        END
        $$
        """
    )
    op.drop_index("uq_asiento_parte_vigente", "asiento", schema=C)
    op.drop_constraint(op.f("ck_asiento_parte"), "asiento", schema=C, type_="check")
    _origenes(ORIGENES_ASIENTO)
    op.drop_column("asiento", "parte_id", schema=C)
    op.drop_index("ix_parte_movimiento_parte", "parte_movimiento", schema=B)
    op.drop_table("parte_movimiento", schema=B)
    op.drop_table("parte_ramo", schema=B)
    op.drop_index("ux_parte_vigente", "parte", schema=B)
    op.drop_index("ix_parte_fecha", "parte", schema=B)
    op.drop_table("parte", schema=B)
