"""Notas con formato (14/12/2026).

- ``actuacion.formato``: el texto con su formato (negrita, alineación, sangría, listas) en HTML
  armado por el sistema a partir de lo que manda el editor. NULL = texto sin formato (todas las
  actuaciones anteriores). ``actuacion.texto`` sigue teniendo el texto plano para buscar, para el
  asistente y para la huella.

La aplicación sigue con SELECT e INSERT sobre ``actuacion`` (permiso de la tabla): no puede
modificar el formato después.

Revision ID: 0037_nota_con_formato
Revises: 0036_recorridos_dibujados
Create Date: 2026-12-14
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037_nota_con_formato"
down_revision: str | None = "0036_recorridos_dibujados"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"


def upgrade() -> None:
    op.add_column("actuacion", sa.Column("formato", sa.Text(), nullable=True), schema=E)


def downgrade() -> None:
    op.drop_column("actuacion", "formato", schema=E)
