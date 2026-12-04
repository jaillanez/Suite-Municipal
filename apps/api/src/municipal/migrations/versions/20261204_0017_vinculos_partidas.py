"""Partidas de recursos y vínculos contables con partidas presupuestarias.

Decidido por el municipio (04/12/2026): mientras no haya plan de cuentas patrimonial, los asientos
propuestos usan las partidas de recursos y de gastos como cuentas. Por eso:

- Se cargan las 34 partidas de recursos de último nivel de la planilla «ejecutado al 27/11»
  (hoja de ingresos): solo código y nombre, sin importes. Las otras 17 filas de esa hoja son
  totales (RECURSOS, TRIBUTARIOS, etc.) y no se imputan. Si un código ya existe, no se toca.
- Un vínculo contable apunta a una cuenta patrimonial **o** a una partida (una sola).

Revision ID: 0017_vinculos_partidas
Revises: 0016_libro_anterior
Create Date: 2026-12-04
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0017_vinculos_partidas"
down_revision: str | None = "0016_libro_anterior"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
C = "contabilidad"
DATOS = Path(__file__).parent.parent / "data" / "partidas_recurso.csv"
ORIGEN = "Planilla «ejecutado al 27/11», hoja de ingresos (recibida el 04/12/2026)"
CARGA = "Carga de partidas de recursos"


def upgrade() -> None:
    with DATOS.open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    ahora = datetime.now(UTC)
    insertar = sa.text(
        f"INSERT INTO {C}.partida (codigo, descripcion, tipo, objeto_prefijo, asignacion, "
        "sector_codigo, activo, origen, actualizado_en, actualizado_por) "
        "VALUES (:codigo, :descripcion, 'recurso', NULL, NULL, NULL, true, :origen, :ahora, :por) "
        "ON CONFLICT (codigo) DO NOTHING"
    )
    for f in filas:
        op.get_bind().execute(
            insertar,
            {
                "codigo": f["codigo"],
                "descripcion": " ".join(f["descripcion"].split()),
                "origen": ORIGEN,
                "ahora": ahora,
                "por": CARGA,
            },
        )

    op.alter_column("vinculo_contable", "cuenta_contable_id", nullable=True, schema=B)
    op.add_column(
        "vinculo_contable", sa.Column("partida_codigo", sa.String(11), nullable=True), schema=B
    )
    op.create_foreign_key(
        op.f("fk_vinculo_contable_partida_codigo_partida"),
        "vinculo_contable",
        "partida",
        ["partida_codigo"],
        ["codigo"],
        source_schema=B,
        referent_schema=C,
    )
    op.create_check_constraint(
        op.f("ck_vinculo_contable_una_cuenta"),
        "vinculo_contable",
        "(cuenta_contable_id IS NULL) <> (partida_codigo IS NULL)",
        schema=B,
    )


def downgrade() -> None:
    hay = op.get_bind().execute(
        sa.text(f"SELECT count(*) FROM {B}.vinculo_contable WHERE partida_codigo IS NOT NULL")
    )
    if hay.scalar_one():
        raise RuntimeError(
            "Hay vínculos contables con partidas: quitarlos antes de volver atrás (no se borran "
            "solos)."
        )
    op.drop_constraint(
        op.f("ck_vinculo_contable_una_cuenta"), "vinculo_contable", type_="check", schema=B
    )
    op.drop_constraint(
        op.f("fk_vinculo_contable_partida_codigo_partida"),
        "vinculo_contable",
        type_="foreignkey",
        schema=B,
    )
    op.drop_column("vinculo_contable", "partida_codigo", schema=B)
    op.alter_column("vinculo_contable", "cuenta_contable_id", nullable=False, schema=B)
    # Las partidas de recursos cargadas quedan: son válidas sin esta revisión y pueden estar en uso.
