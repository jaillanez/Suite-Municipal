"""Logos del membrete de las notas: «notas» (Rivadavia Cumple) y «decretos» (escudo).

Decidido por Jorgeilla el 18/12/2026: «como en el expediente», las notas llevan el logo de la
gestión y los decretos el escudo con «Municipalidad de Rivadavia – San Juan». Un administrador
los sube desde Configuración (PNG o JPG; se guardan como PNG limpio). Sin logo, el membrete es
solo texto.

El logo de las notas viene cargado: es el de «Rivadavia Cumple – Gestión Sergio Miodowsky» que usa
suite-tarjeta (apps/web/public/marca/rivadavia-cumple.png, rama produccion). El escudo no está en
suite-tarjeta: se sube desde Configuración.

Revision ID: 0046_membrete_logos
Revises: 0045_modelos_de_nota
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0046_membrete_logos"
down_revision: str | None = "0045_modelos_de_nota"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
ROL_APP = "municipal_app"
LOGO_NOTAS = Path(__file__).resolve().parent.parent / "data" / "logo-rivadavia-cumple.png"


def upgrade() -> None:
    op.create_table(
        "membrete_logo",
        sa.Column("clave", sa.String(10), nullable=False),
        sa.Column("imagen", sa.LargeBinary(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("clave", name=op.f("pk_membrete_logo")),
        sa.CheckConstraint("clave IN ('notas', 'decretos')", name=op.f("ck_membrete_logo_clave")),
        sa.CheckConstraint("length(imagen) <= 4194304", name=op.f("ck_membrete_logo_largo")),
        schema=E,
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {E}.membrete_logo TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )
    tabla = sa.table(
        "membrete_logo",
        sa.column("clave", sa.String),
        sa.column("imagen", sa.LargeBinary),
        sa.column("actualizado_en", sa.DateTime(timezone=True)),
        sa.column("actualizado_por", sa.String),
        schema=E,
    )
    op.bulk_insert(
        tabla,
        [
            {
                "clave": "notas",
                "imagen": LOGO_NOTAS.read_bytes(),
                "actualizado_en": datetime.now(UTC),
                "actualizado_por": "logo de suite-tarjeta (migración)",
            }
        ],
    )


def downgrade() -> None:
    op.drop_table("membrete_logo", schema=E)
