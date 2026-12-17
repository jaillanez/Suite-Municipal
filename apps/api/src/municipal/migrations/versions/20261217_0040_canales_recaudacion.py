"""Canales de recaudación: reconocer en el extracto por dónde entró cada cobro (17/12/2026).

- ``bancos.canal``: nombre del canal, frases con que el banco escribe sus créditos y sus débitos
  de comisión, y si acredita el total cobrado o el neto. Se editan en Tesorería → Configuración.
- ``bancos.movimiento``: dos tipos nuevos («recaudacion» y «comision_recaudacion»), el canal y el
  bruto de la liquidación (cuando el banco acredita el neto).

Los canales de fábrica salen de cómo figuran en los resúmenes reales del Banco San Juan, cuenta
640, de 2026. Son una propuesta: Tesorería los corrige.

Revision ID: 0040_canales_recaudacion
Revises: 0039_pase_suite_tarjeta
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0040_canales_recaudacion"
down_revision: str | None = "0039_pase_suite_tarjeta"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)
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
)
NUEVOS_TIPOS = ("recaudacion", "comision_recaudacion")

# (nombre, frases de crédito, frases de comisión, acredita)
CANALES = (
    (
        "Plus Pago (botón de pago)",
        "CR BOTON PAGO",
        "COMICION BOTON DE PAGO; COMISION BOTON DE PAGO",
        "bruto",
    ),
    ("Recaudación Banco San Juan (Rentas)", "FV ACR RECAUD", "FV COM CONVENIO RECAUDAC", "bruto"),
    ("Pago Fácil", "SERVICIO ELECTRONICO", "", "neto"),
    ("Rapipago", "GIRE", "", "neto"),
    ("Red Link", "PAGO PAS RED LINK", "", "neto"),
    ("Tarjeta Mastercard", "TC MASTER", "", "neto"),
    ("Transferencias", "CR POR DEBIN; CR TRANS INM HOME BANKING", "", "bruto"),
)


def _lista(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


def _tipos(tipos: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_movimiento_tipo"), "movimiento", schema=B, type_="check")
    op.create_check_constraint(
        op.f("ck_movimiento_tipo"), "movimiento", f"tipo IN ({_lista(tipos)})", schema=B
    )


def upgrade() -> None:
    op.create_table(
        "canal",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("nombre", sa.String(80), nullable=False),
        sa.Column("frases_credito", sa.String(500), nullable=False),
        sa.Column("frases_comision", sa.String(500), nullable=False, server_default=""),
        sa.Column("acredita", sa.String(10), nullable=False),
        sa.Column("orden", sa.Integer, nullable=False),
        sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.CheckConstraint("acredita IN ('bruto', 'neto')", name=op.f("ck_canal_acredita")),
        sa.CheckConstraint("length(trim(nombre)) > 0", name=op.f("ck_canal_nombre")),
        schema=B,
    )
    op.create_index("ux_canal_nombre", "canal", [sa.text("lower(nombre)")], unique=True, schema=B)
    op.add_column(
        "movimiento",
        sa.Column("canal_id", UUID(as_uuid=True), sa.ForeignKey(f"{B}.canal.id"), nullable=True),
        schema=B,
    )
    op.add_column("movimiento", sa.Column("bruto", sa.Numeric(18, 2), nullable=True), schema=B)
    _tipos(TIPOS + NUEVOS_TIPOS)
    op.create_check_constraint(
        op.f("ck_movimiento_canal"),
        "movimiento",
        "(tipo IN ('recaudacion', 'comision_recaudacion')) = (canal_id IS NOT NULL)",
        schema=B,
    )
    op.create_check_constraint(
        op.f("ck_movimiento_bruto"),
        "movimiento",
        "bruto IS NULL OR (tipo = 'recaudacion' AND bruto >= importe)",
        schema=B,
    )
    op.create_index(
        "ix_movimiento_canal",
        "movimiento",
        ["canal_id", "fecha"],
        schema=B,
        postgresql_where="canal_id IS NOT NULL",
    )
    canal = sa.table(
        "canal",
        sa.column("id", UUID(as_uuid=True)),
        sa.column("nombre", sa.String),
        sa.column("frases_credito", sa.String),
        sa.column("frases_comision", sa.String),
        sa.column("acredita", sa.String),
        sa.column("orden", sa.Integer),
        sa.column("activo", sa.Boolean),
        sa.column("actualizado_en", TS),
        sa.column("actualizado_por", sa.String),
        schema=B,
    )
    for orden, (nombre, credito, comision, acredita) in enumerate(CANALES, start=1):
        op.execute(
            canal.insert().values(
                id=sa.func.gen_random_uuid(),
                nombre=nombre,
                frases_credito=credito,
                frases_comision=comision,
                acredita=acredita,
                orden=orden,
                activo=True,
                actualizado_en=sa.func.now(),
                actualizado_por="Carga inicial (extractos Banco San Juan 2026)",
            )
        )
    # Los canales no se borran: se dan de baja.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {B}.canal TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # No se borran datos: si ya hay movimientos de recaudación, la vuelta atrás se frena y avisa.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM {B}.movimiento WHERE canal_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Hay movimientos de recaudación por canal: '
                    'revisarlos y anularlos a mano antes de volver atrás.';
            END IF;
        END
        $$
        """
    )
    op.drop_index("ix_movimiento_canal", "movimiento", schema=B)
    op.drop_constraint(op.f("ck_movimiento_bruto"), "movimiento", schema=B, type_="check")
    op.drop_constraint(op.f("ck_movimiento_canal"), "movimiento", schema=B, type_="check")
    _tipos(TIPOS)
    op.drop_column("movimiento", "bruto", schema=B)
    op.drop_column("movimiento", "canal_id", schema=B)
    op.drop_index("ux_canal_nombre", "canal", schema=B)
    op.drop_table("canal", schema=B)
