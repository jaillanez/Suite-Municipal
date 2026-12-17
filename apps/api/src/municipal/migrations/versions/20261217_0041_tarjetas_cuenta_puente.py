"""Tarjetas con cuenta puente: cobros del día y liquidaciones de la procesadora (17/12/2026).

- ``bancos.cobro_tarjeta``: lo cobrado con tarjeta en el día, por clase (crédito o débito), ramo
  (Inmuebles, Comercio o Varios) y marca. Sale del parte de Tesorería.
- ``bancos.liquidacion_tarjeta``: cada liquidación de la procesadora (Fiserv): número, fecha de
  operación y de pago, cuenta donde acredita, bruto, arancel, IVA, otros descuentos y neto. Se
  vincula con el movimiento del libro banco que la acreditó.
- ``contabilidad.asiento``: origen nuevo «tarjeta» para pasar al diario el asiento del cobro.

Ver `bancos/domain/tarjetas.py`.

Revision ID: 0041_tarjetas_cuenta_puente
Revises: 0040_canales_recaudacion
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0041_tarjetas_cuenta_puente"
down_revision: str | None = "0040_canales_recaudacion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
C = "contabilidad"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)


def _anulacion() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("anulado", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("motivo_anulacion", sa.Text, nullable=False, server_default=""),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "cobro_tarjeta",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("fecha", sa.Date, nullable=False),
        sa.Column("clase", sa.String(10), nullable=False),
        sa.Column("ramo", sa.String(20), nullable=False),
        sa.Column("tarjeta", sa.String(40), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("detalle", sa.String(200), nullable=False, server_default=""),
        *_anulacion(),
        sa.CheckConstraint("clase IN ('credito', 'debito')", name=op.f("ck_cobro_tarjeta_clase")),
        sa.CheckConstraint(
            "ramo IN ('inmuebles', 'comercio', 'varios')", name=op.f("ck_cobro_tarjeta_ramo")
        ),
        sa.CheckConstraint("importe > 0", name=op.f("ck_cobro_tarjeta_importe")),
        schema=B,
    )
    op.create_index("ix_cobro_tarjeta_fecha", "cobro_tarjeta", ["fecha"], schema=B)
    op.create_table(
        "liquidacion_tarjeta",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("numero", sa.String(30), nullable=False),
        sa.Column("tarjeta", sa.String(40), nullable=False),
        sa.Column("clase", sa.String(10), nullable=False),
        sa.Column("fecha_operacion", sa.Date, nullable=False),
        sa.Column("fecha_pago", sa.Date, nullable=False),
        sa.Column(
            "cuenta_id", UUID(as_uuid=True), sa.ForeignKey("tesoreria.cuenta.id"), nullable=False
        ),
        sa.Column("bruto", IMPORTE, nullable=False),
        sa.Column("arancel", IMPORTE, nullable=False),
        sa.Column("iva", IMPORTE, nullable=False),
        sa.Column("otros", IMPORTE, nullable=False),
        sa.Column("neto", IMPORTE, nullable=False),
        sa.Column(
            "movimiento_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{B}.movimiento.id"),
            nullable=True,
        ),
        *_anulacion(),
        sa.CheckConstraint(
            "clase IN ('credito', 'debito')", name=op.f("ck_liquidacion_tarjeta_clase")
        ),
        sa.CheckConstraint(
            "arancel >= 0 AND iva >= 0 AND otros >= 0 AND neto > 0 "
            "AND neto = bruto - arancel - iva - otros",
            name=op.f("ck_liquidacion_tarjeta_importes"),
        ),
        sa.CheckConstraint(
            "fecha_operacion <= fecha_pago", name=op.f("ck_liquidacion_tarjeta_fechas")
        ),
        sa.CheckConstraint(
            "NOT anulado OR movimiento_id IS NULL", name=op.f("ck_liquidacion_tarjeta_anulada")
        ),
        schema=B,
    )
    # Una liquidación vigente por número, marca y clase.
    op.create_index(
        "ux_liquidacion_tarjeta_numero",
        "liquidacion_tarjeta",
        [sa.text("lower(tarjeta)"), "clase", "numero"],
        unique=True,
        schema=B,
        postgresql_where=sa.text("NOT anulado"),
    )
    op.create_index(
        "ix_liquidacion_tarjeta_operacion", "liquidacion_tarjeta", ["fecha_operacion"], schema=B
    )
    op.create_index(
        "ix_liquidacion_tarjeta_movimiento",
        "liquidacion_tarjeta",
        ["movimiento_id"],
        schema=B,
        postgresql_where=sa.text("movimiento_id IS NOT NULL"),
    )
    op.add_column(
        "asiento",
        sa.Column(
            "cobro_tarjeta_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{B}.cobro_tarjeta.id"),
            nullable=True,
        ),
        schema=C,
    )
    op.drop_constraint(op.f("ck_asiento_origen"), "asiento", schema=C, type_="check")
    op.create_check_constraint(
        op.f("ck_asiento_origen"),
        "asiento",
        "origen IN ('manual', 'banco', 'contraasiento', 'tarjeta')",
        schema=C,
    )
    op.create_check_constraint(
        op.f("ck_asiento_tarjeta"),
        "asiento",
        "(origen = 'tarjeta') = (cobro_tarjeta_id IS NOT NULL)",
        schema=C,
    )
    op.create_index(
        "uq_asiento_cobro_tarjeta_vigente",
        "asiento",
        ["cobro_tarjeta_id"],
        unique=True,
        schema=C,
        postgresql_where=sa.text("cobro_tarjeta_id IS NOT NULL AND NOT anulado"),
    )
    # No se borran: se anulan.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {B}.cobro_tarjeta TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {B}.liquidacion_tarjeta TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # No se borran datos: si ya hay cobros o liquidaciones, la vuelta atrás se frena y avisa.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM {B}.cobro_tarjeta)
               OR EXISTS (SELECT 1 FROM {B}.liquidacion_tarjeta) THEN
                RAISE EXCEPTION 'Hay cobros o liquidaciones de tarjeta cargados: '
                    'revisarlos a mano antes de volver atrás.';
            END IF;
        END
        $$
        """
    )
    op.drop_index("uq_asiento_cobro_tarjeta_vigente", "asiento", schema=C)
    op.drop_constraint(op.f("ck_asiento_tarjeta"), "asiento", schema=C, type_="check")
    op.drop_constraint(op.f("ck_asiento_origen"), "asiento", schema=C, type_="check")
    op.create_check_constraint(
        op.f("ck_asiento_origen"),
        "asiento",
        "origen IN ('manual', 'banco', 'contraasiento')",
        schema=C,
    )
    op.drop_column("asiento", "cobro_tarjeta_id", schema=C)
    op.drop_index("ix_liquidacion_tarjeta_movimiento", "liquidacion_tarjeta", schema=B)
    op.drop_index("ix_liquidacion_tarjeta_operacion", "liquidacion_tarjeta", schema=B)
    op.drop_index("ux_liquidacion_tarjeta_numero", "liquidacion_tarjeta", schema=B)
    op.drop_table("liquidacion_tarjeta", schema=B)
    op.drop_index("ix_cobro_tarjeta_fecha", "cobro_tarjeta", schema=B)
    op.drop_table("cobro_tarjeta", schema=B)
