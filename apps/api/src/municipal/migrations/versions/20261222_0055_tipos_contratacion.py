"""Compras: tipos de contratación con topes, pliegos y garantías.

- ``tipo_regla``: lo que exige cada forma de contratación desde una fecha. Arranca vacía: los
  montos salen de la norma 3322/2022 y sin ellos no se controla nada.
- ``contratacion``: el tipo que eligió Compras para cada pedido, con su motivo.
- ``pliego`` y ``garantia``: los archivos del pliego y las garantías que dejan los proveedores.
- ``configuracion.dias_repetidos``: ventana del aviso de pedidos repetidos (solo informa).

Los pedidos que ya existen quedan sin tipo: su preventiva conserva la forma que se le puso.

Revision ID: 0055_tipos_contratacion
Revises: 0054_conciliaciones_abiertas
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0055_tipos_contratacion"
down_revision: str | None = "0054_conciliaciones_abiertas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "compras"
ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
FORMA = "gasto.forma_contratacion.id"


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    referida = destino.split(".")[-2]
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{referida}")
    )


def upgrade() -> None:
    op.add_column("configuracion", sa.Column("dias_repetidos", sa.Integer()), schema=C)
    op.create_check_constraint(
        op.f("ck_configuracion_dias_repetidos"),
        "configuracion",
        "dias_repetidos BETWEEN 1 AND 365",
        schema=C,
    )
    # Es un aviso, no un control: arranca en 30 días y se cambia o se apaga en Configuración.
    op.execute(f"UPDATE {C}.configuracion SET dias_repetidos = 30")
    op.create_table(
        "tipo_regla",
        sa.Column("forma_id", UUID, nullable=False),
        sa.Column("vigente_desde", sa.Date(), nullable=False),
        sa.Column("tope", sa.Numeric(18, 2), nullable=True),
        sa.Column("sin_tope", sa.Boolean(), nullable=False),
        sa.Column("minimo_presupuestos", sa.Integer(), nullable=True),
        sa.Column("lleva_pliego", sa.Boolean(), nullable=False),
        sa.Column("garantia_oferta", sa.Boolean(), nullable=False),
        sa.Column("garantia_oferta_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("garantia_cumplimiento", sa.Boolean(), nullable=False),
        sa.Column("garantia_cumplimiento_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("forma_id", "vigente_desde", name=op.f("pk_tipo_regla")),
        _fk("tipo_regla", "forma_id", FORMA),
        sa.CheckConstraint(
            "tope > 0 AND NOT sin_tope OR tope IS NULL", name=op.f("ck_tipo_regla_tope")
        ),
        sa.CheckConstraint("minimo_presupuestos > 0", name=op.f("ck_tipo_regla_minimo")),
        sa.CheckConstraint(
            "garantia_oferta_pct > 0 AND garantia_oferta_pct <= 100 AND garantia_oferta "
            "OR garantia_oferta_pct IS NULL",
            name=op.f("ck_tipo_regla_garantia_oferta"),
        ),
        sa.CheckConstraint(
            "garantia_cumplimiento_pct > 0 AND garantia_cumplimiento_pct <= 100 "
            "AND garantia_cumplimiento OR garantia_cumplimiento_pct IS NULL",
            name=op.f("ck_tipo_regla_garantia_cumplimiento"),
        ),
        schema=C,
    )
    op.create_table(
        "contratacion",
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("forma_id", UUID, nullable=False),
        sa.Column("sugerida_id", UUID, nullable=True),
        sa.Column("importe", sa.Numeric(18, 2), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("motivo_adjudicacion", sa.Text(), nullable=False),
        sa.Column("elegida_en", TS, nullable=False),
        sa.Column("elegida_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("pedido_id", name=op.f("pk_contratacion")),
        _fk("contratacion", "pedido_id", f"{C}.pedido.id"),
        _fk("contratacion", "forma_id", FORMA),
        _fk("contratacion", "sugerida_id", FORMA),
        schema=C,
    )
    op.create_table(
        "pliego",
        sa.Column("id", UUID, nullable=False),
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("descripcion", sa.String(120), nullable=False),
        sa.Column("nombre", sa.String(150), nullable=False),
        sa.Column("tipo", sa.String(40), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        sa.Column("subido_en", TS, nullable=False),
        sa.Column("subido_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pliego")),
        _fk("pliego", "pedido_id", f"{C}.pedido.id"),
        sa.CheckConstraint("tamano > 0", name=op.f("ck_pliego_tamano")),
        schema=C,
    )
    op.create_index(op.f("ix_pliego_pedido_id"), "pliego", ["pedido_id"], schema=C)
    op.create_table(
        "garantia",
        sa.Column("id", UUID, nullable=False),
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("clase", sa.String(12), nullable=False),
        sa.Column("instrumento", sa.String(200), nullable=False),
        sa.Column("importe", sa.Numeric(18, 2), nullable=False),
        sa.Column("recibida_el", sa.Date(), nullable=False),
        sa.Column("vence_el", sa.Date(), nullable=True),
        sa.Column("devuelta_el", sa.Date(), nullable=True),
        sa.Column("creada_en", TS, nullable=False),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("devuelta_por", sa.String(120), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_garantia")),
        _fk("garantia", "pedido_id", f"{C}.pedido.id"),
        _fk("garantia", "proveedor_id", "proveedores.proveedor.id"),
        sa.CheckConstraint("clase IN ('oferta', 'cumplimiento')", name=op.f("ck_garantia_clase")),
        sa.CheckConstraint("importe > 0", name=op.f("ck_garantia_importe")),
        sa.CheckConstraint("devuelta_el >= recibida_el", name=op.f("ck_garantia_devuelta")),
        schema=C,
    )
    op.create_index(op.f("ix_garantia_pedido_id"), "garantia", ["pedido_id"], schema=C)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {C}.contratacion TO {ROL_APP};
                -- Se borran solo para corregir una carga equivocada; queda en la auditoría.
                GRANT SELECT, INSERT, UPDATE, DELETE
                    ON {C}.tipo_regla, {C}.pliego, {C}.garantia TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tabla in ("garantia", "pliego", "contratacion", "tipo_regla"):
        op.drop_table(tabla, schema=C)
    op.drop_constraint(
        op.f("ck_configuracion_dias_repetidos"), "configuracion", schema=C, type_="check"
    )
    op.drop_column("configuracion", "dias_repetidos", schema=C)
