"""Caja: boletas de Rentas por código de barras y cobro con tarjeta o transferencia (20/12/2026).

- ``concepto.codigo_boleta``: el código de tributo de la boleta (posiciones 18-19 del código de
  barras, por ejemplo «03» para Contribución sobre Inmuebles). Al leer una boleta se propone el
  concepto que tiene ese código. ``concepto.ramo``: Inmuebles, Comercio o Varios, para pasar los
  cobros con tarjeta a la cuenta puente de Tesorería → Tarjetas.
- ``posnet``: los posnet de la caja (por ejemplo, «Clover Mini · Fiserv»). Los carga Tesorería.
- ``cobro``: medios ``tarjeta`` (clase, marca, cupón, posnet) y ``transferencia`` (cuenta del
  municipio y número de operación).
- ``cobro_linea``: número de boleta, código de barras y vencimiento aplicado.
- ``boleta_cobrada``: una boleta se cobra una sola vez en la caja (se libera al anular el cobro).
- ``bancos.cobro_tarjeta.caja_cobro_id``: el cobro con tarjeta que nace de un recibo de la caja.

Revision ID: 0050_caja_boletas_medios
Revises: 0049_conciliacion_canal
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0050_caja_boletas_medios"
down_revision: str | None = "0049_conciliacion_canal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "caja"
B = "bancos"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
ROL_APP = "municipal_app"


def upgrade() -> None:
    op.add_column("concepto", sa.Column("codigo_boleta", sa.String(2), nullable=True), schema=C)
    op.add_column("concepto", sa.Column("ramo", sa.String(20), nullable=True), schema=C)
    op.create_unique_constraint(
        op.f("uq_concepto_codigo_boleta"), "concepto", ["codigo_boleta"], schema=C
    )
    op.create_check_constraint(
        op.f("ck_concepto_codigo_boleta"),
        "concepto",
        "codigo_boleta IS NULL OR codigo_boleta ~ '^[0-9]{2}$'",
        schema=C,
    )
    op.create_check_constraint(
        op.f("ck_concepto_ramo"),
        "concepto",
        "ramo IS NULL OR ramo IN ('inmuebles', 'comercio', 'varios')",
        schema=C,
    )

    op.create_table(
        "posnet",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_posnet")),
        sa.UniqueConstraint("nombre", name=op.f("uq_posnet_nombre")),
        schema=C,
    )

    for nombre, tipo in (
        ("tarjeta_clase", sa.String(10)),
        ("tarjeta_marca", sa.String(40)),
        ("tarjeta_cupon", sa.String(30)),
        ("transferencia_referencia", sa.String(40)),
    ):
        op.add_column("cobro", sa.Column(nombre, tipo, nullable=False, server_default=""), schema=C)
    op.add_column("cobro", sa.Column("posnet_id", UUID, nullable=True), schema=C)
    op.add_column("cobro", sa.Column("transferencia_cuenta_id", UUID, nullable=True), schema=C)
    op.create_foreign_key(
        op.f("fk_cobro_posnet_id_posnet"),
        "cobro",
        "posnet",
        ["posnet_id"],
        ["id"],
        source_schema=C,
        referent_schema=C,
    )
    op.create_foreign_key(
        op.f("fk_cobro_transferencia_cuenta_id_cuenta"),
        "cobro",
        "cuenta",
        ["transferencia_cuenta_id"],
        ["id"],
        source_schema=C,
        referent_schema="tesoreria",
    )
    op.drop_constraint(op.f("ck_cobro_medio"), "cobro", schema=C, type_="check")
    op.create_check_constraint(
        op.f("ck_cobro_medio"),
        "cobro",
        "medio IN ('efectivo', 'cheque', 'tarjeta', 'transferencia')",
        schema=C,
    )
    op.create_check_constraint(
        op.f("ck_cobro_tarjeta"),
        "cobro",
        "(medio = 'tarjeta') = (tarjeta_clase IN ('credito', 'debito'))",
        schema=C,
    )
    op.create_check_constraint(
        op.f("ck_cobro_transferencia"),
        "cobro",
        "(medio = 'transferencia') = (transferencia_cuenta_id IS NOT NULL)",
        schema=C,
    )

    op.add_column(
        "cobro_linea",
        sa.Column("boleta_numero", sa.String(12), nullable=False, server_default=""),
        schema=C,
    )
    op.add_column(
        "cobro_linea",
        sa.Column("codigo_barras", sa.String(50), nullable=False, server_default=""),
        schema=C,
    )
    op.add_column(
        "cobro_linea", sa.Column("boleta_vencimiento", sa.Date(), nullable=True), schema=C
    )

    op.create_table(
        "boleta_cobrada",
        sa.Column("boleta_numero", sa.String(12), nullable=False),
        sa.Column("cobro_id", UUID, nullable=False),
        sa.PrimaryKeyConstraint("boleta_numero", name=op.f("pk_boleta_cobrada")),
        sa.ForeignKeyConstraint(
            ["cobro_id"],
            [f"{C}.cobro.id"],
            name=op.f("fk_boleta_cobrada_cobro_id_cobro"),
        ),
        schema=C,
    )

    op.add_column("cobro_tarjeta", sa.Column("caja_cobro_id", UUID, nullable=True), schema=B)
    op.create_foreign_key(
        op.f("fk_cobro_tarjeta_caja_cobro_id_cobro"),
        "cobro_tarjeta",
        "cobro",
        ["caja_cobro_id"],
        ["id"],
        source_schema=B,
        referent_schema=C,
    )
    op.create_index("ix_cobro_tarjeta_caja", "cobro_tarjeta", ["caja_cobro_id"], schema=B)

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {C}.posnet TO {ROL_APP};
                -- Al anular un cobro la boleta vuelve a quedar libre.
                GRANT SELECT, INSERT, DELETE ON {C}.boleta_cobrada TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    # Los cobros con tarjeta o transferencia no caben en el esquema anterior: no se borran.
    hay = op.get_bind().scalar(
        sa.text(f"SELECT count(*) FROM {C}.cobro WHERE medio IN ('tarjeta', 'transferencia')")
    )
    if hay:
        raise RuntimeError(
            "Hay cobros de caja con tarjeta o transferencia: "
            "no se puede volver atrás sin perderlos."
        )
    op.drop_index("ix_cobro_tarjeta_caja", table_name="cobro_tarjeta", schema=B)
    op.drop_constraint(
        op.f("fk_cobro_tarjeta_caja_cobro_id_cobro"), "cobro_tarjeta", schema=B, type_="foreignkey"
    )
    op.drop_column("cobro_tarjeta", "caja_cobro_id", schema=B)
    op.drop_table("boleta_cobrada", schema=C)
    for nombre in ("boleta_vencimiento", "codigo_barras", "boleta_numero"):
        op.drop_column("cobro_linea", nombre, schema=C)
    op.drop_constraint(op.f("ck_cobro_transferencia"), "cobro", schema=C, type_="check")
    op.drop_constraint(op.f("ck_cobro_tarjeta"), "cobro", schema=C, type_="check")
    op.drop_constraint(op.f("ck_cobro_medio"), "cobro", schema=C, type_="check")
    op.create_check_constraint(
        op.f("ck_cobro_medio"), "cobro", "medio IN ('efectivo', 'cheque')", schema=C
    )
    op.drop_constraint(
        op.f("fk_cobro_transferencia_cuenta_id_cuenta"), "cobro", schema=C, type_="foreignkey"
    )
    op.drop_constraint(op.f("fk_cobro_posnet_id_posnet"), "cobro", schema=C, type_="foreignkey")
    for nombre in (
        "transferencia_cuenta_id",
        "posnet_id",
        "transferencia_referencia",
        "tarjeta_cupon",
        "tarjeta_marca",
        "tarjeta_clase",
    ):
        op.drop_column("cobro", nombre, schema=C)
    op.drop_table("posnet", schema=C)
    op.drop_constraint(op.f("ck_concepto_ramo"), "concepto", schema=C, type_="check")
    op.drop_constraint(op.f("ck_concepto_codigo_boleta"), "concepto", schema=C, type_="check")
    op.drop_constraint(op.f("uq_concepto_codigo_boleta"), "concepto", schema=C, type_="unique")
    op.drop_column("concepto", "ramo", schema=C)
    op.drop_column("concepto", "codigo_boleta", schema=C)
