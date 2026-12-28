"""En un baldío, cada bonificación va a la mitad, una sobre el resultado de la otra (artículo 7).

Lo definió el municipio el 2026-12-28. Sigue siendo una opción de Rentas → Configuración.

Revision ID: 0078_baldio_mitad
Revises: 0077_correo_revisado
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0078_baldio_mitad"
down_revision: str | None = "0077_correo_revisado"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE rentas.configuracion SET orden_baldio = 'mitad_primero'")


def downgrade() -> None:
    op.execute("UPDATE rentas.configuracion SET orden_baldio = 'tope_primero'")
