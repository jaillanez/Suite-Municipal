"""La OTA 2027 queda confirmada y una norma se puede confirmar sin número.

Lo pidió el usuario el 2026-12-27. La marca solo impide cambiar los valores por error.

Revision ID: 0075_ota_confirmada
Revises: 0074_antenas
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0075_ota_confirmada"
down_revision: str | None = "0074_antenas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_norma_confirmada"), "norma", schema="rentas", type_="check")
    op.execute(
        "WITH n AS (UPDATE rentas.norma SET confirmada = true, actualizado_en = now(), "
        "actualizado_por = 'Instalación' "
        "WHERE nombre = 'OTA 2027' AND vigente_desde = DATE '2027-01-01' AND NOT confirmada "
        "RETURNING id) "
        "INSERT INTO auditoria.evento "
        "(id, ocurrido_en, actor_id, accion, entidad, entidad_id, datos) "
        "SELECT gen_random_uuid(), now(), 'sistema', 'rentas.norma_modificada', 'norma', "
        "n.id::text, '{\"confirmada\": true}'::jsonb FROM n"
    )


def downgrade() -> None:
    # La regla anterior no admite una norma confirmada sin número.
    op.execute("UPDATE rentas.norma SET confirmada = false WHERE numero = ''")
    op.create_check_constraint(
        op.f("ck_norma_confirmada"), "norma", "NOT confirmada OR numero <> ''", schema="rentas"
    )
