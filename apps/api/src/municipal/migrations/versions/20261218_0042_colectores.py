"""Colectores y sus rendiciones (18/12/2026).

- ``bancos.colector``: número (el del informe de recaudaciones), nombre y porcentaje.
- ``bancos.rendicion_colector``: lo que un colector entregó un día, de un ramo, por una vía
  (efectivo, depósito o transferencia a una cuenta, tarjeta de crédito o de débito), con el
  porcentaje y la comisión del colector de ese momento.
- ``bancos.movimiento``: tipo y origen nuevos «colector» (la rendición depositada en el banco).
- ``contabilidad.asiento``: origen nuevo «colector» para pasar al diario las rendiciones que no
  pasan por el libro banco.

Ver `bancos/domain/colectores.py`.

Revision ID: 0042_colectores
Revises: 0041_tarjetas_cuenta_puente
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0042_colectores"
down_revision: str | None = "0041_tarjetas_cuenta_puente"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
C = "contabilidad"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
TIPOS = (
    "transferencia_recibida",
    "deposito",
    "credito_bancario",
    "pago",
    "debito_bancario",
    "transferencia_salida",
    "transferencia_entrada",
    "cheque_anterior",
    "ingreso_anterior",
    "egreso_anterior",
    "recaudacion",
    "comision_recaudacion",
)
ORIGENES = ("manual", "pago", "caja", "extracto", "transferencia", "importado")
ORIGENES_ASIENTO = ("manual", "banco", "contraasiento", "tarjeta")


def _lista(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


def _restricciones(tipos: tuple[str, ...], origenes: tuple[str, ...], asiento: tuple[str, ...]):  # type: ignore[no-untyped-def]
    op.drop_constraint(op.f("ck_movimiento_tipo"), "movimiento", schema=B, type_="check")
    op.drop_constraint(op.f("ck_movimiento_origen"), "movimiento", schema=B, type_="check")
    op.create_check_constraint(
        op.f("ck_movimiento_tipo"), "movimiento", f"tipo IN ({_lista(tipos)})", schema=B
    )
    op.create_check_constraint(
        op.f("ck_movimiento_origen"), "movimiento", f"origen IN ({_lista(origenes)})", schema=B
    )
    op.drop_constraint(op.f("ck_asiento_origen"), "asiento", schema=C, type_="check")
    op.create_check_constraint(
        op.f("ck_asiento_origen"), "asiento", f"origen IN ({_lista(asiento)})", schema=C
    )


def upgrade() -> None:
    op.create_table(
        "colector",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("numero", sa.Integer, nullable=False, unique=True),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("porcentaje", sa.Numeric(5, 2), nullable=False),
        sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.CheckConstraint("numero > 0", name=op.f("ck_colector_numero")),
        sa.CheckConstraint("porcentaje BETWEEN 0 AND 100", name=op.f("ck_colector_porcentaje")),
        schema=B,
    )
    op.create_table(
        "rendicion_colector",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "colector_id", UUID(as_uuid=True), sa.ForeignKey(f"{B}.colector.id"), nullable=False
        ),
        sa.Column("fecha", sa.Date, nullable=False),
        sa.Column("ramo", sa.String(20), nullable=False),
        sa.Column("destino", sa.String(20), nullable=False),
        sa.Column(
            "cuenta_id", UUID(as_uuid=True), sa.ForeignKey("tesoreria.cuenta.id"), nullable=True
        ),
        sa.Column(
            "movimiento_id", UUID(as_uuid=True), sa.ForeignKey(f"{B}.movimiento.id"), nullable=True
        ),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("porcentaje", sa.Numeric(5, 2), nullable=False),
        sa.Column("comision", IMPORTE, nullable=False),
        sa.Column("detalle", sa.String(300), nullable=False, server_default=""),
        sa.Column("anulado", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("motivo_anulacion", sa.Text, nullable=False, server_default=""),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.CheckConstraint(
            "ramo IN ('inmuebles', 'comercio', 'varios')", name=op.f("ck_rendicion_colector_ramo")
        ),
        sa.CheckConstraint(
            "destino IN ('efectivo', 'banco', 'tarjeta_credito', 'tarjeta_debito')",
            name=op.f("ck_rendicion_colector_destino"),
        ),
        sa.CheckConstraint(
            "(destino = 'banco') = (cuenta_id IS NOT NULL AND movimiento_id IS NOT NULL)",
            name=op.f("ck_rendicion_colector_banco"),
        ),
        sa.CheckConstraint(
            "importe > 0 AND comision >= 0 AND porcentaje BETWEEN 0 AND 100",
            name=op.f("ck_rendicion_colector_importes"),
        ),
        schema=B,
    )
    op.create_index("ix_rendicion_colector_fecha", "rendicion_colector", ["fecha"], schema=B)
    op.create_index(
        "ux_rendicion_colector_movimiento",
        "rendicion_colector",
        ["movimiento_id"],
        unique=True,
        schema=B,
        postgresql_where=sa.text("movimiento_id IS NOT NULL"),
    )
    op.add_column(
        "asiento",
        sa.Column(
            "rendicion_colector_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{B}.rendicion_colector.id"),
            nullable=True,
        ),
        schema=C,
    )
    _restricciones((*TIPOS, "colector"), (*ORIGENES, "colector"), (*ORIGENES_ASIENTO, "colector"))
    op.create_check_constraint(
        op.f("ck_asiento_colector"),
        "asiento",
        "(origen = 'colector') = (rendicion_colector_id IS NOT NULL)",
        schema=C,
    )
    op.create_index(
        "uq_asiento_rendicion_colector_vigente",
        "asiento",
        ["rendicion_colector_id"],
        unique=True,
        schema=C,
        postgresql_where=sa.text("rendicion_colector_id IS NOT NULL AND NOT anulado"),
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {B}.colector TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {B}.rendicion_colector TO {ROL_APP};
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
            IF EXISTS (SELECT 1 FROM {B}.colector) THEN
                RAISE EXCEPTION 'Hay colectores cargados: revisarlos a mano antes de volver atrás.';
            END IF;
        END
        $$
        """
    )
    op.drop_index("uq_asiento_rendicion_colector_vigente", "asiento", schema=C)
    op.drop_constraint(op.f("ck_asiento_colector"), "asiento", schema=C, type_="check")
    _restricciones(TIPOS, ORIGENES, ORIGENES_ASIENTO)
    op.drop_column("asiento", "rendicion_colector_id", schema=C)
    op.drop_index("ux_rendicion_colector_movimiento", "rendicion_colector", schema=B)
    op.drop_index("ix_rendicion_colector_fecha", "rendicion_colector", schema=B)
    op.drop_table("rendicion_colector", schema=B)
    op.drop_table("colector", schema=B)
