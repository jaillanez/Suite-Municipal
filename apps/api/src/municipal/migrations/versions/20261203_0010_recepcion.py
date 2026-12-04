"""Gasto: remito conformado (Suministro), facturas (Compras) y compromiso de gastos (Contaduría).

Revision ID: 0010_recepcion
Revises: 0009_gasto
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_recepcion"
down_revision: str | None = "0009_gasto"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
G = "gasto"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{destino.split('.')[1]}")
    )


def upgrade() -> None:
    # Suministro (Recepción de Bienes): la oficina sembrada en la etapa 6 con el código SUM.
    op.add_column(
        "configuracion",
        sa.Column("oficina_suministro", sa.String(12), nullable=False, server_default="SUM"),
        schema=G,
    )
    op.alter_column("configuracion", "oficina_suministro", server_default=None, schema=G)
    op.create_foreign_key(
        op.f("fk_configuracion_oficina_suministro_oficina"),
        "configuracion",
        "oficina",
        ["oficina_suministro"],
        ["codigo"],
        source_schema=G,
        referent_schema="expedientes",
    )

    op.drop_constraint(op.f("ck_numerador_tipo"), "numerador", schema=G)
    op.create_check_constraint(
        op.f("ck_numerador_tipo"),
        "numerador",
        "tipo IN ('preventiva', 'intervencion', 'compromiso')",
        schema=G,
    )

    op.create_table(
        "remito",
        sa.Column("id", UUID, nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("numero", sa.String(30), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("anulado", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remito")),
        _fk("remito", "preventiva_id", f"{G}.preventiva.id"),
        _fk("remito", "proveedor_id", "proveedores.proveedor.id"),
        schema=G,
    )
    op.create_index(
        "uq_remito_vigente_por_proveedor",
        "remito",
        ["preventiva_id", "proveedor_id"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulado"),
    )

    op.create_table(
        "factura",
        sa.Column("id", UUID, nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("tipo", sa.String(1), nullable=False),
        sa.Column("punto_venta", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("cae", sa.String(14), nullable=False),
        sa.Column("anulada", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulada_por", sa.String(120), nullable=True),
        sa.Column("anulada_en", TS, nullable=True),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_factura")),
        _fk("factura", "preventiva_id", f"{G}.preventiva.id"),
        _fk("factura", "proveedor_id", "proveedores.proveedor.id"),
        sa.CheckConstraint("tipo IN ('A', 'B', 'C')", name=op.f("ck_factura_tipo")),
        sa.CheckConstraint("importe > 0", name=op.f("ck_factura_importe_positivo")),
        schema=G,
    )
    op.create_index(
        "uq_factura_vigente_por_proveedor",
        "factura",
        ["preventiva_id", "proveedor_id"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulada"),
    )
    # La misma factura no se puede usar en dos expedientes.
    op.create_index(
        "uq_factura_comprobante",
        "factura",
        ["proveedor_id", "tipo", "punto_venta", "numero"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulada"),
    )

    op.create_table(
        "compromiso",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_compromiso")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_compromiso_numero")),
        sa.UniqueConstraint("preventiva_id", name=op.f("uq_compromiso_preventiva_id")),
        _fk("compromiso", "preventiva_id", f"{G}.preventiva.id"),
        sa.CheckConstraint("numero > 0", name=op.f("ck_compromiso_numero_positivo")),
        schema=G,
    )

    op.create_table(
        "compromiso_linea",
        sa.Column("compromiso_id", UUID, nullable=False),
        sa.Column("factura_id", UUID, nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.PrimaryKeyConstraint("compromiso_id", "factura_id", name=op.f("pk_compromiso_linea")),
        _fk("compromiso_linea", "compromiso_id", f"{G}.compromiso.id"),
        _fk("compromiso_linea", "factura_id", f"{G}.factura.id"),
        schema=G,
    )

    # Remitos y facturas solo se agregan o se anulan; el compromiso no se modifica.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {G}.remito TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {G}.factura TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.compromiso TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.compromiso_linea TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    for tabla in ("compromiso_linea", "compromiso", "factura", "remito"):
        op.execute(f"DROP TABLE {G}.{tabla}")
    op.execute(f"DELETE FROM {G}.numerador WHERE tipo = 'compromiso'")
    op.drop_constraint(op.f("ck_numerador_tipo"), "numerador", schema=G)
    op.create_check_constraint(
        op.f("ck_numerador_tipo"), "numerador", "tipo IN ('preventiva', 'intervencion')", schema=G
    )
    op.drop_constraint(
        op.f("fk_configuracion_oficina_suministro_oficina"), "configuracion", schema=G
    )
    op.drop_column("configuracion", "oficina_suministro", schema=G)
