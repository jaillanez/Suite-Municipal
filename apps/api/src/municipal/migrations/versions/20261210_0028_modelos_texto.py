"""Modelos de texto del expediente: la sugerencia en gris que se acepta con Tab.

Una fila por modelo (`clave`): el texto puede llevar variables entre llaves ({asunto},
{expediente}, {oficina}, {oficina_destino}, {motivo}) que la pantalla completa con los datos del
expediente. Los edita un administrador desde Configuración. Se cargan BORRADORES a revisar: no
salen de modelos reales del municipio (pendientes).

Revision ID: 0028_modelos_texto
Revises: 0027_asistente
Create Date: 2026-12-10
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0028_modelos_texto"
down_revision: str | None = "0027_asistente"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

A = "asistente"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)

MODELOS = (
    (
        "nota_inicial",
        "Nota inicial (la primera actuación de la oficina que inicia el expediente)",
        "{oficina} solicita: {asunto}.\n\nSe adjunta la documentación correspondiente.\n\n"
        "Sin otro particular, saludo atentamente.",
    ),
    (
        "pase",
        "Providencia de pase",
        "Pasen las presentes actuaciones a {oficina_destino}{motivo}.",
    ),
    ("actuacion", "Otra actuación (informe, nota o documento)", ""),
)


def upgrade() -> None:
    tabla = op.create_table(
        "modelo_texto",
        sa.Column("clave", sa.String(30), nullable=False),
        sa.Column("titulo", sa.String(120), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("clave", name=op.f("pk_modelo_texto")),
        sa.CheckConstraint("length(texto) <= 4000", name=op.f("ck_modelo_texto_largo")),
        schema=A,
    )
    op.bulk_insert(
        tabla,
        [
            {
                "clave": c,
                "titulo": t,
                "texto": x,
                "actualizado_en": datetime.now(UTC),
                "actualizado_por": "migración (borrador a revisar)",
            }
            for c, t, x in MODELOS
        ],
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT ON {A}.modelo_texto TO {ROL_APP};
                GRANT UPDATE (texto, actualizado_en, actualizado_por)
                    ON {A}.modelo_texto TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.drop_table("modelo_texto", schema=A)
