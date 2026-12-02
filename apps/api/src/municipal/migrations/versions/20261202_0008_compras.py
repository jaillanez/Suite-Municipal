"""Compras: artículos, pedido con ítems, presupuestos y cuadro comparativo con adjudicación.

Revision ID: 0008_compras
Revises: 0007_expedientes
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_compras"
down_revision: str | None = "0007_expedientes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
C = "compras"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {C}")

    configuracion = op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("oficina_compras", sa.String(12), nullable=False),
        sa.Column("max_presupuestos", sa.Integer(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuracion")),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_una_fila")),
        sa.CheckConstraint(
            "max_presupuestos BETWEEN 1 AND 12", name=op.f("ck_configuracion_max_presupuestos")
        ),
        sa.ForeignKeyConstraint(
            ["oficina_compras"],
            ["expedientes.oficina.codigo"],
            name=op.f("fk_configuracion_oficina_compras_oficina"),
        ),
        schema=C,
    )

    op.create_table(
        "articulo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("codigo", sa.String(20), nullable=False),
        sa.Column("descripcion", sa.String(200), nullable=False),
        sa.Column("unidad", sa.String(40), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_articulo")),
        sa.UniqueConstraint("codigo", name=op.f("uq_articulo_codigo")),
        sa.CheckConstraint("codigo = upper(codigo)", name=op.f("ck_articulo_codigo_mayusculas")),
        schema=C,
    )

    op.create_table(
        "numerador",
        sa.Column("anio", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("anio", name=op.f("pk_numerador")),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_numerador_ultimo_positivo")),
        schema=C,
    )

    op.create_table(
        "pedido",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("expediente_id", UUID, nullable=False),
        sa.Column("oficina_solicitante", sa.String(12), nullable=False),
        sa.Column("oficina_destino", sa.String(12), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("confirmado_en", TS, nullable=True),
        sa.Column("confirmado_por", sa.String(120), nullable=True),
        sa.Column("adjudicado_en", TS, nullable=True),
        sa.Column("adjudicado_por", sa.String(120), nullable=True),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pedido")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_pedido_numero")),
        # Un pedido por expediente, como en el expediente real.
        sa.UniqueConstraint("expediente_id", name=op.f("uq_pedido_expediente")),
        sa.ForeignKeyConstraint(
            ["expediente_id"],
            ["expedientes.expediente.id"],
            name=op.f("fk_pedido_expediente_id_expediente"),
        ),
        sa.ForeignKeyConstraint(
            ["oficina_solicitante"],
            ["expedientes.oficina.codigo"],
            name=op.f("fk_pedido_oficina_solicitante_oficina"),
        ),
        sa.ForeignKeyConstraint(
            ["oficina_destino"],
            ["expedientes.oficina.codigo"],
            name=op.f("fk_pedido_oficina_destino_oficina"),
        ),
        sa.CheckConstraint(
            "estado IN ('borrador', 'confirmado', 'adjudicado')", name=op.f("ck_pedido_estado")
        ),
        sa.CheckConstraint("numero > 0", name=op.f("ck_pedido_numero_positivo")),
        schema=C,
    )

    op.create_table(
        "pedido_item",
        sa.Column("id", UUID, nullable=False),
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("descripcion", sa.String(300), nullable=False),
        sa.Column("cantidad", sa.Numeric(14, 3), nullable=False),
        sa.Column("unidad", sa.String(40), nullable=False),
        sa.Column("articulo_id", UUID, nullable=True),
        sa.Column("presupuesto_adjudicado_id", UUID, nullable=True),
        sa.Column("motivo_adjudicacion", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pedido_item")),
        sa.ForeignKeyConstraint(
            ["pedido_id"], [f"{C}.pedido.id"], name=op.f("fk_pedido_item_pedido_id_pedido")
        ),
        sa.ForeignKeyConstraint(
            ["articulo_id"], [f"{C}.articulo.id"], name=op.f("fk_pedido_item_articulo_id_articulo")
        ),
        sa.CheckConstraint("cantidad > 0", name=op.f("ck_pedido_item_cantidad_positiva")),
        schema=C,
    )
    op.create_index("ix_pedido_item_pedido", "pedido_item", ["pedido_id", "orden"], schema=C)

    op.create_table(
        "presupuesto",
        sa.Column("id", UUID, nullable=False),
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("columna", sa.Integer(), nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("proveedor_cuit", sa.String(11), nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("cargado_en", TS, nullable=False),
        sa.Column("cargado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_presupuesto")),
        sa.UniqueConstraint("pedido_id", "columna", name=op.f("uq_presupuesto_columna")),
        sa.UniqueConstraint("pedido_id", "proveedor_id", name=op.f("uq_presupuesto_proveedor")),
        sa.ForeignKeyConstraint(
            ["pedido_id"], [f"{C}.pedido.id"], name=op.f("fk_presupuesto_pedido_id_pedido")
        ),
        sa.ForeignKeyConstraint(
            ["proveedor_id"],
            ["proveedores.proveedor.id"],
            name=op.f("fk_presupuesto_proveedor_id_proveedor"),
        ),
        sa.CheckConstraint("columna BETWEEN 1 AND 12", name=op.f("ck_presupuesto_columna")),
        schema=C,
    )
    op.create_foreign_key(
        op.f("fk_pedido_item_presupuesto_adjudicado_id_presupuesto"),
        "pedido_item",
        "presupuesto",
        ["presupuesto_adjudicado_id"],
        ["id"],
        source_schema=C,
        referent_schema=C,
    )

    op.create_table(
        "precio",
        sa.Column("presupuesto_id", UUID, nullable=False),
        sa.Column("item_id", UUID, nullable=False),
        sa.Column("precio_unitario", sa.Numeric(18, 4), nullable=False),
        sa.PrimaryKeyConstraint("presupuesto_id", "item_id", name=op.f("pk_precio")),
        sa.ForeignKeyConstraint(
            ["presupuesto_id"],
            [f"{C}.presupuesto.id"],
            name=op.f("fk_precio_presupuesto_id_presupuesto"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], [f"{C}.pedido_item.id"], name=op.f("fk_precio_item_id_pedido_item")
        ),
        sa.CheckConstraint("precio_unitario > 0", name=op.f("ck_precio_positivo")),
        schema=C,
    )

    # Compras es la oficina COMP sembrada en la etapa 6 (Dirección de Compras); 6 presupuestos
    # como columnas tiene el cuadro comparativo real. Ambos se cambian desde Configuración.
    op.bulk_insert(
        configuracion,
        [
            {
                "id": 1,
                "oficina_compras": "COMP",
                "max_presupuestos": 6,
                "actualizado_en": datetime.now(UTC),
                "actualizado_por": "Carga inicial (cuadro comparativo del expediente 8192-D-2026)",
            }
        ],
    )

    # Mientras el pedido está en preparación se pueden quitar ítems; mientras no está adjudicado,
    # Compras puede quitar o corregir un presupuesto. Lo cerrado queda en la auditoría.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {C} TO {ROL_APP};
                REVOKE ALL ON ALL TABLES IN SCHEMA {C} FROM {ROL_APP};
                GRANT SELECT, UPDATE ON {C}.configuracion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.articulo TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.numerador TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.pedido TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {C}.pedido_item TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {C}.presupuesto TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {C}.precio TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TABLE {C}.precio")
    op.execute(
        f"ALTER TABLE {C}.pedido_item "
        "DROP CONSTRAINT fk_pedido_item_presupuesto_adjudicado_id_presupuesto"
    )
    op.execute(f"DROP TABLE {C}.presupuesto")
    op.execute(f"DROP TABLE {C}.pedido_item")
    op.execute(f"DROP TABLE {C}.pedido")
    op.execute(f"DROP TABLE {C}.numerador")
    op.execute(f"DROP TABLE {C}.articulo")
    op.execute(f"DROP TABLE {C}.configuracion")
    op.execute(f"DROP SCHEMA {C}")
