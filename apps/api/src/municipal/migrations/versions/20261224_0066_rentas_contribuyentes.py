"""Rentas: la ficha de cada persona o empresa y los inmuebles que son suyos.

- ``rentas.contribuyente``: una persona (por su DNI) o empresa (por su CUIT). No guarda más datos:
  el nombre y los movimientos salen de cada módulo.
- ``contribuyente_inmueble``: de quién es cada inmueble, confirmado por alguien de Rentas. Hace
  falta porque el padrón del sistema actual trae el nombre del titular, pero no su documento.

Las dos arrancan vacías. No cambia tablas existentes.

Revision ID: 0066_rentas_contribuyentes
Revises: 0065_rentas_informes
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0066_rentas_contribuyentes"
down_revision: str | None = "0065_rentas_informes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "rentas"
ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "contribuyente",
        sa.Column("id", UUID, nullable=False),
        sa.Column("documento", sa.String(11), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contribuyente")),
        sa.UniqueConstraint("documento", name=op.f("uq_contribuyente_documento")),
        sa.CheckConstraint("documento ~ '^[0-9]{8,11}$'", name=op.f("ck_contribuyente_documento")),
        schema=E,
    )
    op.create_table(
        "contribuyente_inmueble",
        sa.Column("contribuyente_id", UUID, nullable=False),
        sa.Column("nomenclatura", sa.String(15), nullable=False),
        sa.Column("confirmado_por", sa.String(120), nullable=False),
        sa.Column("confirmado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint(
            "contribuyente_id", "nomenclatura", name=op.f("pk_contribuyente_inmueble")
        ),
        sa.ForeignKeyConstraint(
            ["contribuyente_id"],
            [f"{E}.contribuyente.id"],
            name=op.f("fk_contribuyente_inmueble_contribuyente_id_contribuyente"),
        ),
        schema=E,
    )
    op.create_index(
        op.f("ix_contribuyente_inmueble_nomenclatura"),
        "contribuyente_inmueble",
        ["nomenclatura"],
        schema=E,
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT ON {E}.contribuyente TO {ROL_APP};
                GRANT SELECT, INSERT, DELETE ON {E}.contribuyente_inmueble TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_table("contribuyente_inmueble", schema=E)
    op.drop_table("contribuyente", schema=E)
