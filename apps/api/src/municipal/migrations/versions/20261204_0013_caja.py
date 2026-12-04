"""Caja de Tesorería: apertura, cobros con recibo, depósitos y cierre con arqueo.

Revision ID: 0013_caja
Revises: 0012_bancos
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_caja"
down_revision: str | None = "0012_bancos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
C = "caja"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{destino.split('.')[1]}")
    )


def _anulacion() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("anulado", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
    ]


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {C}")

    op.create_table(
        "numerador",
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("tipo", "anio", name=op.f("pk_numerador")),
        sa.CheckConstraint("tipo IN ('recibo')", name=op.f("ck_numerador_tipo")),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_numerador_ultimo")),
        schema=C,
    )

    for tabla in ("caja", "concepto"):
        activa = "activa" if tabla == "caja" else "activo"
        op.create_table(
            tabla,
            sa.Column("id", UUID, nullable=False),
            sa.Column("nombre", sa.String(120), nullable=False),
            sa.Column(activa, sa.Boolean(), nullable=False),
            sa.Column("actualizado_en", TS, nullable=False),
            sa.Column("actualizado_por", sa.String(120), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{tabla}")),
            sa.UniqueConstraint("nombre", name=op.f(f"uq_{tabla}_nombre")),
            schema=C,
        )

    op.create_table(
        "sesion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("caja_id", UUID, nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("fondo_inicial", IMPORTE, nullable=False),
        sa.Column("motivo_fondo", sa.Text(), nullable=False),
        sa.Column("abierta_por", sa.String(120), nullable=False),
        sa.Column("abierta_en", TS, nullable=False),
        sa.Column("cerrada", sa.Boolean(), nullable=False),
        sa.Column("efectivo_esperado", IMPORTE, nullable=True),
        sa.Column("efectivo_contado", IMPORTE, nullable=True),
        sa.Column("diferencia", IMPORTE, nullable=True),
        sa.Column("motivo_diferencia", sa.Text(), nullable=False),
        sa.Column("cerrada_por", sa.String(120), nullable=True),
        sa.Column("cerrada_en", TS, nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sesion")),
        sa.UniqueConstraint("caja_id", "fecha", name=op.f("uq_sesion_caja_fecha")),
        _fk("sesion", "caja_id", f"{C}.caja.id"),
        sa.CheckConstraint("fondo_inicial >= 0", name=op.f("ck_sesion_fondo")),
        sa.CheckConstraint(
            "NOT cerrada OR (efectivo_contado IS NOT NULL AND efectivo_esperado IS NOT NULL "
            "AND diferencia = efectivo_contado - efectivo_esperado)",
            name=op.f("ck_sesion_arqueo"),
        ),
        schema=C,
    )
    op.create_index(
        "uq_sesion_abierta_por_caja",
        "sesion",
        ["caja_id"],
        unique=True,
        schema=C,
        postgresql_where=sa.text("NOT cerrada"),
    )

    op.create_table(
        "deposito",
        sa.Column("id", UUID, nullable=False),
        sa.Column("sesion_id", UUID, nullable=False),
        sa.Column("cuenta_id", UUID, nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("comprobante", sa.String(40), nullable=False),
        sa.Column("efectivo", IMPORTE, nullable=False),
        sa.Column("cheques", IMPORTE, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        *_anulacion(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deposito")),
        _fk("deposito", "sesion_id", f"{C}.sesion.id"),
        _fk("deposito", "cuenta_id", "tesoreria.cuenta.id"),
        sa.CheckConstraint(
            "efectivo >= 0 AND cheques >= 0 AND importe > 0 AND importe = efectivo + cheques",
            name=op.f("ck_deposito_importes"),
        ),
        schema=C,
    )

    op.create_table(
        "cobro",
        sa.Column("id", UUID, nullable=False),
        sa.Column("sesion_id", UUID, nullable=False),
        sa.Column("caja_id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("contribuyente", sa.String(200), nullable=False),
        sa.Column("documento", sa.String(20), nullable=False),
        sa.Column("medio", sa.String(20), nullable=False),
        sa.Column("cheque_banco", sa.String(80), nullable=False),
        sa.Column("cheque_numero", sa.String(30), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("deposito_id", UUID, nullable=True),
        *_anulacion(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cobro")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_cobro_numero")),
        _fk("cobro", "sesion_id", f"{C}.sesion.id"),
        _fk("cobro", "caja_id", f"{C}.caja.id"),
        _fk("cobro", "deposito_id", f"{C}.deposito.id"),
        sa.CheckConstraint("medio IN ('efectivo', 'cheque')", name=op.f("ck_cobro_medio")),
        sa.CheckConstraint("importe > 0", name=op.f("ck_cobro_importe_positivo")),
        sa.CheckConstraint(
            "(medio = 'cheque') = (cheque_numero <> '')", name=op.f("ck_cobro_cheque")
        ),
        sa.CheckConstraint(
            "deposito_id IS NULL OR medio = 'cheque'", name=op.f("ck_cobro_deposito_cheque")
        ),
        schema=C,
    )
    op.create_index("ix_cobro_sesion", "cobro", ["sesion_id"], schema=C)

    op.create_table(
        "cobro_linea",
        sa.Column("id", UUID, nullable=False),
        sa.Column("cobro_id", UUID, nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("concepto_id", UUID, nullable=False),
        sa.Column("concepto_nombre", sa.String(120), nullable=False),
        sa.Column("detalle", sa.String(200), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cobro_linea")),
        _fk("cobro_linea", "cobro_id", f"{C}.cobro.id"),
        _fk("cobro_linea", "concepto_id", f"{C}.concepto.id"),
        sa.CheckConstraint("importe > 0", name=op.f("ck_cobro_linea_importe_positivo")),
        schema=C,
    )

    # El depósito de la caja entra al libro banco: el movimiento apunta al depósito.
    op.create_foreign_key(
        op.f("fk_movimiento_deposito_id_deposito"),
        "movimiento",
        "deposito",
        ["deposito_id"],
        ["id"],
        source_schema="bancos",
        referent_schema=C,
    )
    op.create_index(
        "uq_movimiento_deposito",
        "movimiento",
        ["deposito_id"],
        unique=True,
        schema="bancos",
        postgresql_where=sa.text("deposito_id IS NOT NULL"),
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {C} TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.numerador TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.caja TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.concepto TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.sesion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.deposito TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.cobro TO {ROL_APP};
                GRANT SELECT, INSERT ON {C}.cobro_linea TO {ROL_APP};
                REVOKE DELETE ON ALL TABLES IN SCHEMA {C} FROM {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(
        "UPDATE bancos.renglon SET movimiento_id = NULL, conciliado_por = NULL, "
        "conciliado_en = NULL, automatico = false WHERE movimiento_id IN "
        "(SELECT id FROM bancos.movimiento WHERE deposito_id IS NOT NULL)"
    )
    op.execute(
        "DELETE FROM bancos.extracto_pendiente WHERE movimiento_id IN "
        "(SELECT id FROM bancos.movimiento WHERE deposito_id IS NOT NULL)"
    )
    op.execute("DELETE FROM bancos.movimiento WHERE deposito_id IS NOT NULL")
    op.drop_index("uq_movimiento_deposito", table_name="movimiento", schema="bancos")
    op.drop_constraint(op.f("fk_movimiento_deposito_id_deposito"), "movimiento", schema="bancos")
    op.execute(f"DROP SCHEMA {C} CASCADE")
