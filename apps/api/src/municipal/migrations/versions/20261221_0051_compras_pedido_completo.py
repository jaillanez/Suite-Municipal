"""Compras: pedido completo (para qué, rubro, valor estimado, cuándo, dónde, partida, necesidad).

- ``pedido``: datos nuevos, todos opcionales en la base para no tocar los pedidos ya cargados.
- ``configuracion.datos_obligatorios``: cuáles exige el sistema para confirmar un pedido (de
  entrada, solo la justificación).

Revision ID: 0051_compras_pedido
Revises: 0050_caja_boletas_medios
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0051_compras_pedido"
down_revision: str | None = "0050_caja_boletas_medios"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "compras"
UUID = postgresql.UUID(as_uuid=True)

COLUMNAS = (
    ("justificacion", sa.Text(), ""),
    ("lugar_entrega", sa.String(200), ""),
    ("valor_estimado", sa.Numeric(18, 2), None),
    ("fecha_necesaria", sa.Date(), None),
    ("rubro_id", UUID, None),
    ("partida_codigo", sa.String(11), None),
    ("necesidad_id", UUID, None),
)
REFERENCIAS = (
    ("rubro_id", "rubro", "proveedores", "id"),
    ("partida_codigo", "partida", "contabilidad", "codigo"),
    ("necesidad_id", "necesidad", "presupuesto", "id"),
)


def upgrade() -> None:
    for nombre, tipo, defecto in COLUMNAS:
        op.add_column(
            "pedido",
            sa.Column(nombre, tipo, nullable=defecto is None, server_default=defecto),
            schema=C,
        )
    op.create_check_constraint(
        op.f("ck_pedido_valor_estimado"),
        "pedido",
        "valor_estimado IS NULL OR valor_estimado > 0",
        schema=C,
    )
    for columna, tabla, esquema, clave in REFERENCIAS:
        op.create_foreign_key(
            op.f(f"fk_pedido_{columna}_{tabla}"),
            "pedido",
            tabla,
            [columna],
            [clave],
            source_schema=C,
            referent_schema=esquema,
        )
        op.create_index(op.f(f"ix_pedido_{columna}"), "pedido", [columna], schema=C)
    op.add_column(
        "configuracion",
        sa.Column(
            "datos_obligatorios",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("""'["justificacion"]'::jsonb"""),
        ),
        schema=C,
    )


def downgrade() -> None:
    op.drop_column("configuracion", "datos_obligatorios", schema=C)
    for columna, tabla, _, _ in reversed(REFERENCIAS):
        op.drop_index(op.f(f"ix_pedido_{columna}"), table_name="pedido", schema=C)
        op.drop_constraint(
            op.f(f"fk_pedido_{columna}_{tabla}"), "pedido", schema=C, type_="foreignkey"
        )
    op.drop_constraint(op.f("ck_pedido_valor_estimado"), "pedido", schema=C, type_="check")
    for nombre, _, _ in reversed(COLUMNAS):
        op.drop_column("pedido", nombre, schema=C)
