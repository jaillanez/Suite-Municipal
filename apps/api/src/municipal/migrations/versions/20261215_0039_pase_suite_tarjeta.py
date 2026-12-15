"""Registro del pase de datos desde suite-tarjeta (15/12/2026).

El programa ``python -m municipal.pase`` copia los datos reales de Habilitaciones (y, más
adelante, de Contabilidad) desde una copia de la base de suite-tarjeta. Cada corrida es un
**lote** y cada fila copiada queda anotada en ``pase.registro`` con su tabla, su id en 1908 y
su id en suite-tarjeta.

Sirve para tres cosas:
- no copiar dos veces lo mismo (la clave es tabla + id de origen);
- verificar (contar lo copiado por tabla);
- volver atrás: ``python -m municipal.pase deshacer`` borra solo lo que trajo ese lote.

Lo usa únicamente el rol migrador (el mismo que corre Alembic). La aplicación no lo ve.

Revision ID: 0039_pase_suite_tarjeta
Revises: 0038_recorridos_en_filas
Create Date: 2026-12-15
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0039_pase_suite_tarjeta"
down_revision: str | None = "0038_recorridos_en_filas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

P = "pase"
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {P}")
    op.create_table(
        "lote",
        sa.Column("id", UUID(as_uuid=True), nullable=False),
        sa.Column("modulo", sa.String(30), nullable=False),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("origen", sa.String(240), nullable=False),
        sa.Column("iniciado_en", TS, nullable=False),
        sa.Column("terminado_en", TS, nullable=True),
        sa.Column("deshecho_en", TS, nullable=True),
        sa.Column("resumen", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lote")),
        sa.CheckConstraint("estado IN ('COPIADO', 'DESHECHO')", name=op.f("ck_lote_estado")),
        schema=P,
    )
    op.create_table(
        "registro",
        sa.Column("lote_id", UUID(as_uuid=True), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("tabla", sa.String(80), nullable=False),
        sa.Column("id_destino", sa.String(80), nullable=False),
        sa.Column("id_origen", sa.String(80), nullable=False),
        sa.PrimaryKeyConstraint("tabla", "id_origen", name=op.f("pk_registro")),
        sa.ForeignKeyConstraint(
            ["lote_id"], [f"{P}.lote.id"], name=op.f("fk_registro_lote_id_lote")
        ),
        schema=P,
    )
    op.create_index("ix_registro_lote", "registro", ["lote_id", "orden"], schema=P)


def downgrade() -> None:
    op.execute(f"DROP SCHEMA IF EXISTS {P} CASCADE")
