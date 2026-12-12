"""Asistente: lectura de PDF adjuntos y preguntas libres (12/12/2026).

- ``configuracion.leer_adjuntos``: si el asistente manda el texto de los PDF adjuntos (con los
  datos personales ocultos). Arranca APAGADO: lo enciende un administrador.
- ``sugerencia.tipo`` admite «pregunta» (pregunta libre sobre el expediente).

Revision ID: 0035_asistente_lectura
Revises: 0034_vinculos
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035_asistente_lectura"
down_revision: str | None = "0034_vinculos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

A = "asistente"


def _tipos(valores: str) -> None:
    op.drop_constraint(op.f("ck_sugerencia_tipo"), "sugerencia", schema=A, type_="check")
    op.create_check_constraint(
        op.f("ck_sugerencia_tipo"), "sugerencia", f"tipo IN ({valores})", schema=A
    )


def upgrade() -> None:
    op.add_column(
        "configuracion",
        sa.Column("leer_adjuntos", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=A,
    )
    _tipos("'resumen', 'actuacion', 'pase', 'pregunta'")


def downgrade() -> None:
    op.execute(f"UPDATE {A}.sugerencia SET tipo = 'resumen' WHERE tipo = 'pregunta'")
    _tipos("'resumen', 'actuacion', 'pase'")
    op.drop_column("configuracion", "leer_adjuntos", schema=A)
