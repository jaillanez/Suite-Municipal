"""La declaración jurada 2027 de los comercios abre el 27/12/2026.

El usuario pidió dejar todo activo como si ya fuera enero de 2027. El vencimiento no cambia. Si
alguien ya eligió otra fecha de apertura, no se toca.

Revision ID: 0076_ddjj_abre_ya
Revises: 0075_ota_confirmada
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0076_ddjj_abre_ya"
down_revision: str | None = "0075_ota_confirmada"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _mover(desde: str, hasta: str) -> None:
    op.execute(
        f"WITH e AS (UPDATE declaraciones.ejercicio SET abre_el = DATE '{hasta}', "
        "actualizado_en = now(), actualizado_por = 'Instalación' "
        f"WHERE anio = 2027 AND abre_el = DATE '{desde}' RETURNING anio) "
        "INSERT INTO auditoria.evento "
        "(id, ocurrido_en, actor_id, accion, entidad, entidad_id, datos) "
        "SELECT gen_random_uuid(), now(), 'sistema', 'declaraciones.ejercicio', 'ejercicio', "
        f"e.anio::text, jsonb_build_object('anterior', jsonb_build_object('abre_el', '{desde}'), "
        f"'nuevo', jsonb_build_object('abre_el', '{hasta}')) FROM e"
    )


def upgrade() -> None:
    _mover("2027-01-01", "2026-12-27")


def downgrade() -> None:
    _mover("2026-12-27", "2027-01-01")
