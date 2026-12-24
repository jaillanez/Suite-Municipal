"""Rentas: liquidación de aranceles y su cobro en la caja.

- ``rentas.liquidacion`` y ``liquidacion_linea``: lo que tiene que pagar una persona, con número por
  año, vencimiento, el inmueble o comercio al que corresponde y el cálculo de cada renglón como
  quedó al emitirla.
- ``rentas.rubro_oficina``: qué oficina liquida cada rubro, además de la de Rentas.
- ``rentas.configuracion.dias_vencimiento``: días para pagar una liquidación. Arranca en 30; es una
  propuesta, la ordenanza no fija un plazo.
- ``caja.concepto_rubro``: con qué concepto de la caja se cobra cada rubro.
- ``caja.liquidacion_cobrada``: una liquidación se cobra una sola vez; al anular el cobro se libera.

Revision ID: 0064_rentas_liquidaciones
Revises: 0063_rentas_valores
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0064_rentas_liquidaciones"
down_revision: str | None = "0063_rentas_valores"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "rentas"
C = "caja"
ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    referida = destino.split(".")[-2]
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{referida}")
    )


def upgrade() -> None:
    op.add_column(
        "configuracion",
        sa.Column("dias_vencimiento", sa.Integer(), nullable=False, server_default="30"),
        schema=E,
    )
    op.alter_column("configuracion", "dias_vencimiento", server_default=None, schema=E)
    op.create_check_constraint(
        op.f("ck_configuracion_dias_vencimiento"),
        "configuracion",
        "dias_vencimiento BETWEEN 0 AND 365",
        schema=E,
    )
    op.create_table(
        "rubro_oficina",
        sa.Column("grupo", sa.String(20), nullable=False),
        sa.Column("oficina_codigo", sa.String(12), nullable=False),
        sa.PrimaryKeyConstraint("grupo", "oficina_codigo", name=op.f("pk_rubro_oficina")),
        _fk("rubro_oficina", "oficina_codigo", "expedientes.oficina.codigo"),
        schema=E,
    )
    op.create_table(
        "numerador",
        sa.Column("anio", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("anio", name=op.f("pk_numerador")),
        schema=E,
    )
    op.create_table(
        "liquidacion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("vence_el", sa.Date(), nullable=False),
        sa.Column("contribuyente", sa.String(200), nullable=False),
        sa.Column("documento", sa.String(20), nullable=False),
        sa.Column("objeto", sa.String(10), nullable=False),
        sa.Column("objeto_numero", sa.String(20), nullable=False),
        sa.Column("referencia", sa.String(200), nullable=False),
        sa.Column("importe", sa.Numeric(18, 2), nullable=False),
        sa.Column("normas", sa.String(300), nullable=False),
        sa.Column("anulada", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulada_por", sa.String(120), nullable=True),
        sa.Column("anulada_en", TS, nullable=True),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_liquidacion")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_liquidacion_anio")),
        sa.CheckConstraint("importe > 0", name=op.f("ck_liquidacion_importe")),
        sa.CheckConstraint("vence_el >= fecha", name=op.f("ck_liquidacion_vence_el")),
        sa.CheckConstraint(
            "objeto IN ('inmueble', 'comercio', 'ninguno') "
            "AND (objeto = 'ninguno') = (objeto_numero = '')",
            name=op.f("ck_liquidacion_objeto"),
        ),
        schema=E,
    )
    op.create_index(op.f("ix_liquidacion_fecha"), "liquidacion", ["fecha"], schema=E)
    op.create_table(
        "liquidacion_linea",
        sa.Column("liquidacion_id", UUID, nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("concepto_codigo", sa.String(60), nullable=False),
        sa.Column("grupo", sa.String(20), nullable=False),
        sa.Column("nombre", sa.String(250), nullable=False),
        sa.Column("importe", sa.Numeric(18, 2), nullable=False),
        sa.Column("pasos", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("liquidacion_id", "orden", name=op.f("pk_liquidacion_linea")),
        _fk("liquidacion_linea", "liquidacion_id", f"{E}.liquidacion.id"),
        _fk("liquidacion_linea", "concepto_codigo", f"{E}.concepto.codigo"),
        sa.CheckConstraint("importe > 0", name=op.f("ck_liquidacion_linea_importe")),
        schema=E,
    )
    op.create_table(
        "concepto_rubro",
        sa.Column("grupo", sa.String(20), nullable=False),
        sa.Column("concepto_id", UUID, nullable=False),
        sa.PrimaryKeyConstraint("grupo", name=op.f("pk_concepto_rubro")),
        _fk("concepto_rubro", "concepto_id", f"{C}.concepto.id"),
        schema=C,
    )
    op.create_table(
        "liquidacion_cobrada",
        sa.Column("liquidacion_id", UUID, nullable=False),
        sa.Column("cobro_id", UUID, nullable=False),
        sa.PrimaryKeyConstraint("liquidacion_id", name=op.f("pk_liquidacion_cobrada")),
        _fk("liquidacion_cobrada", "liquidacion_id", f"{E}.liquidacion.id"),
        _fk("liquidacion_cobrada", "cobro_id", f"{C}.cobro.id"),
        schema=C,
    )
    op.create_index(
        op.f("ix_liquidacion_cobrada_cobro_id"), "liquidacion_cobrada", ["cobro_id"], schema=C
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {E}.numerador, {E}.liquidacion TO {ROL_APP};
                -- Una liquidación emitida no se corrige: se anula y se hace otra.
                GRANT SELECT, INSERT ON {E}.liquidacion_linea TO {ROL_APP};
                GRANT SELECT, INSERT, DELETE ON {E}.rubro_oficina TO {ROL_APP};
                GRANT SELECT, INSERT, DELETE
                    ON {C}.concepto_rubro, {C}.liquidacion_cobrada TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_table("liquidacion_cobrada", schema=C)
    op.drop_table("concepto_rubro", schema=C)
    for tabla in ("liquidacion_linea", "liquidacion", "numerador", "rubro_oficina"):
        op.drop_table(tabla, schema=E)
    op.drop_constraint(
        op.f("ck_configuracion_dias_vencimiento"), "configuracion", schema=E, type_="check"
    )
    op.drop_column("configuracion", "dias_vencimiento", schema=E)
