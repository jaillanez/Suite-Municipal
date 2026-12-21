"""Compras: pedido de precios a proveedores.

- ``solicitud``: hasta cuándo se reciben los presupuestos de un pedido y en qué condiciones.
- ``invitacion``: a quién se le pidió precio, su enlace personal (solo el hash) y si avisó que no
  cotiza.
- ``presupuesto``: validez, plazo de entrega, forma de pago y si lo cargó Compras o el proveedor.
- ``presupuesto_archivo``: el presupuesto original.
- ``pedido_item.desierto``: renglón que nadie cotizó y se deja afuera de la adjudicación.
- ``configuracion.invitar_por_correo``: apagado de entrada; lo prende un administrador.

Revision ID: 0052_compras_cotizacion
Revises: 0051_compras_pedido
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0052_compras_cotizacion"
down_revision: str | None = "0051_compras_pedido"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "compras"
ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "solicitud",
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("cierre_en", TS, nullable=False),
        sa.Column("condiciones", sa.Text(), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("pedido_id", name=op.f("pk_solicitud")),
        sa.ForeignKeyConstraint(
            ["pedido_id"], [f"{C}.pedido.id"], name=op.f("fk_solicitud_pedido_id_pedido")
        ),
        schema=C,
    )
    op.create_table(
        "invitacion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("enlace_hash", sa.String(64), nullable=True),
        sa.Column("enlace_en", TS, nullable=True),
        sa.Column("enviada_en", TS, nullable=True),
        sa.Column("respondida_en", TS, nullable=True),
        sa.Column("no_cotiza_en", TS, nullable=True),
        sa.Column("no_cotiza_motivo", sa.String(500), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitacion")),
        sa.UniqueConstraint("pedido_id", "proveedor_id", name=op.f("uq_invitacion_proveedor")),
        sa.UniqueConstraint("enlace_hash", name=op.f("uq_invitacion_enlace_hash")),
        sa.ForeignKeyConstraint(
            ["pedido_id"],
            [f"{C}.solicitud.pedido_id"],
            name=op.f("fk_invitacion_pedido_id_solicitud"),
        ),
        sa.ForeignKeyConstraint(
            ["proveedor_id"],
            ["proveedores.proveedor.id"],
            name=op.f("fk_invitacion_proveedor_id_proveedor"),
        ),
        schema=C,
    )
    op.create_table(
        "presupuesto_archivo",
        sa.Column("presupuesto_id", UUID, nullable=False),
        sa.Column("nombre", sa.String(150), nullable=False),
        sa.Column("tipo", sa.String(40), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        sa.Column("subido_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("presupuesto_id", name=op.f("pk_presupuesto_archivo")),
        sa.ForeignKeyConstraint(
            ["presupuesto_id"],
            [f"{C}.presupuesto.id"],
            name=op.f("fk_presupuesto_archivo_presupuesto_id_presupuesto"),
        ),
        sa.CheckConstraint("tamano > 0", name=op.f("ck_presupuesto_archivo_tamano")),
        schema=C,
    )
    op.add_column("presupuesto", sa.Column("valido_hasta", sa.Date(), nullable=True), schema=C)
    for nombre in ("plazo_entrega", "forma_pago"):
        op.add_column(
            "presupuesto",
            sa.Column(nombre, sa.String(200), nullable=False, server_default=""),
            schema=C,
        )
    op.add_column(
        "presupuesto",
        sa.Column("origen", sa.String(10), nullable=False, server_default="compras"),
        schema=C,
    )
    op.create_check_constraint(
        op.f("ck_presupuesto_origen"), "presupuesto", "origen IN ('compras', 'proveedor')", schema=C
    )
    op.add_column(
        "pedido_item",
        sa.Column("desierto", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=C,
    )
    op.create_check_constraint(
        op.f("ck_pedido_item_desierto"),
        "pedido_item",
        "NOT desierto OR presupuesto_adjudicado_id IS NULL",
        schema=C,
    )
    op.add_column(
        "configuracion",
        sa.Column("invitar_por_correo", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=C,
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {C}.solicitud TO {ROL_APP};
                -- Se puede sacar a un invitado que todavía no contestó.
                GRANT SELECT, INSERT, UPDATE, DELETE ON {C}.invitacion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {C}.presupuesto_archivo TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_column("configuracion", "invitar_por_correo", schema=C)
    op.drop_constraint(op.f("ck_pedido_item_desierto"), "pedido_item", schema=C, type_="check")
    op.drop_column("pedido_item", "desierto", schema=C)
    op.drop_constraint(op.f("ck_presupuesto_origen"), "presupuesto", schema=C, type_="check")
    for nombre in ("origen", "forma_pago", "plazo_entrega", "valido_hasta"):
        op.drop_column("presupuesto", nombre, schema=C)
    for tabla in ("presupuesto_archivo", "invitacion", "solicitud"):
        op.drop_table(tabla, schema=C)
