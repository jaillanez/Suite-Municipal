"""Rentas: informes del sistema actual, solo para consultar.

- ``rentas.informe``: cada Excel subido, con la fecha a la que son sus datos y quién lo subió.
- ``informe_inmueble``, ``informe_cuota`` e ``informe_plan``: lo que trajo. Se borran con él.

No es el padrón ni la deuda de 1908: no se usan para cobrar ni para certificar. No carga datos.

Revision ID: 0065_rentas_informes
Revises: 0064_rentas_liquidaciones
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0065_rentas_informes"
down_revision: str | None = "0064_rentas_liquidaciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "rentas"
ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)


def _texto(nombre: str, largo: int) -> sa.Column[str]:
    return sa.Column(nombre, sa.String(largo), nullable=False)


def _entero(nombre: str) -> sa.Column[int]:
    return sa.Column(nombre, sa.Integer(), autoincrement=False, nullable=False)


def _del_informe(tabla: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["informe_id"],
        [f"{E}.informe.id"],
        name=op.f(f"fk_{tabla}_informe_id_informe"),
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "informe",
        sa.Column("id", UUID, nullable=False),
        _texto("tipo", 10),
        sa.Column("fecha", sa.Date(), nullable=False),
        _texto("detalle", 200),
        _texto("huella", 64),
        _entero("cantidad"),
        _entero("sin_leer"),
        _texto("subido_por", 120),
        sa.Column("subido_en", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_informe")),
        sa.UniqueConstraint("huella", name=op.f("uq_informe_huella")),
        sa.CheckConstraint("tipo IN ('padron', 'cuenta', 'planes')", name=op.f("ck_informe_tipo")),
        schema=E,
    )
    op.create_table(
        "informe_inmueble",
        sa.Column("informe_id", UUID, nullable=False),
        _texto("nomenclatura", 15),
        _texto("titular", 200),
        _texto("domicilio", 300),
        _texto("barrio", 100),
        _texto("parcela", 40),
        sa.Column("alta", sa.Date(), nullable=True),
        sa.Column("baja", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("informe_id", "nomenclatura", name=op.f("pk_informe_inmueble")),
        _del_informe("informe_inmueble"),
        schema=E,
    )
    op.create_table(
        "informe_cuota",
        sa.Column("informe_id", UUID, nullable=False),
        _entero("anio"),
        _entero("cuota"),
        sa.Column("importe", sa.Numeric(18, 2), nullable=False),
        sa.Column("bonificacion", sa.Numeric(18, 2), nullable=False),
        sa.Column("vence_el", sa.Date(), nullable=True),
        sa.Column("pagada_el", sa.Date(), nullable=True),
        _texto("plan", 20),
        sa.PrimaryKeyConstraint("informe_id", "anio", "cuota", name=op.f("pk_informe_cuota")),
        _del_informe("informe_cuota"),
        schema=E,
    )
    op.create_table(
        "informe_plan",
        sa.Column("informe_id", UUID, nullable=False),
        _entero("numero"),
        _texto("nomenclatura", 15),
        _texto("titular", 200),
        _texto("domicilio", 300),
        sa.Column("emitido_el", sa.Date(), nullable=True),
        _entero("cuotas"),
        _entero("impagas"),
        _texto("suscriptor", 200),
        _texto("documento", 11),
        _texto("telefono", 60),
        _texto("correo", 120),
        sa.PrimaryKeyConstraint("informe_id", "numero", name=op.f("pk_informe_plan")),
        _del_informe("informe_plan"),
        schema=E,
    )
    for tabla in ("informe_inmueble", "informe_plan"):
        op.create_index(op.f(f"ix_{tabla}_nomenclatura"), tabla, ["nomenclatura"], schema=E)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                -- Sin UPDATE: un informe no se corrige, se borra y se sube de nuevo.
                GRANT SELECT, INSERT, DELETE ON {E}.informe, {E}.informe_inmueble,
                    {E}.informe_cuota, {E}.informe_plan TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tabla in ("informe_plan", "informe_cuota", "informe_inmueble", "informe"):
        op.drop_table(tabla, schema=E)
