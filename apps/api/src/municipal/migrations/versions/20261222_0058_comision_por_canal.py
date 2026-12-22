"""Bancos: comisión que cada empresa de cobro descuenta de lo que acredita.

- ``bancos.canal.porcentaje``: cuánto descuenta la empresa (con IVA), si se sabe. Vacío = varía o
  no se conoce: la comisión se registra a mano. Solo para los canales que acreditan el neto.
- ``bancos.grupo.es_comision``: la ``diferencia`` (libro − banco) de esa conciliación es la
  comisión de la empresa del canal.
- Red Link y Rapipago llevan el porcentaje comprobado contra los resúmenes del Banco San Juan de
  enero a octubre de 2026 (4 % y 2,95 %, más IVA). Se agregan Naranja, Cabal y Data, que
  aparecen en esos resúmenes, sin porcentaje: no hay uno estable.

Revision ID: 0058_comision_por_canal
Revises: 0057_reglas_adaptables
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0058_comision_por_canal"
down_revision: str | None = "0057_reglas_adaptables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
AUTOR = "Carga inicial (extractos Banco San Juan 2026)"

PORCENTAJES = {"Red Link": "4.84", "Rapipago": "3.5695"}

# (nombre, cómo figura en el extracto, cómo figura en el libro del sistema anterior)
NUEVOS = (
    ("Tarjeta Naranja", "TARJETA NARANJA", "TARJ CREDITO NARANJA; TARJ DE CREDITO NARANJA"),
    ("Tarjeta Cabal", "TARJETA CREDITO CABAL", "TARJ CREDITO CABAL; TARJ DE CREDITO CABAL"),
    ("Tarjeta Data", "DATA 2000", "TARJ DATA CREDITO; TARJ CREDITO DATA; TARJ DE CREDITO DATA"),
)


def upgrade() -> None:
    op.add_column("canal", sa.Column("porcentaje", sa.Numeric(7, 4), nullable=True), schema=B)
    op.create_check_constraint(
        op.f("ck_canal_porcentaje"),
        "canal",
        "porcentaje IS NULL OR (acredita = 'neto' AND porcentaje > 0 AND porcentaje < 100)",
        schema=B,
    )
    op.add_column(
        "grupo",
        sa.Column("es_comision", sa.Boolean, nullable=False, server_default=sa.false()),
        schema=B,
    )
    op.create_check_constraint(
        op.f("ck_grupo_es_comision"),
        "grupo",
        "NOT es_comision OR (canal_id IS NOT NULL AND diferencia IS NOT NULL AND diferencia > 0)",
        schema=B,
    )
    for nombre, porcentaje in PORCENTAJES.items():
        op.execute(
            sa.text(
                f"UPDATE {B}.canal SET porcentaje = CAST(:p AS numeric) "
                "WHERE nombre = :n AND acredita = 'neto'"
            ).bindparams(p=porcentaje, n=nombre)
        )
    # Gana el primer canal según el orden: van antes que «Transferencias», que es más general.
    op.execute(
        sa.text(
            f"UPDATE {B}.canal SET orden = orden + {len(NUEVOS)} WHERE orden >= "
            f"(SELECT orden FROM {B}.canal WHERE nombre = 'Transferencias')"
        )
    )
    for i, (nombre, credito, libro) in enumerate(NUEVOS):
        op.execute(
            sa.text(
                f"INSERT INTO {B}.canal (id, nombre, frases_credito, frases_comision, "
                "frases_libro, acredita, orden, activo, actualizado_en, actualizado_por) "
                "SELECT gen_random_uuid(), CAST(:n AS varchar), :c, '', :l, 'neto', "
                f"coalesce((SELECT orden - {len(NUEVOS) - i} FROM {B}.canal "
                "WHERE nombre = 'Transferencias'), "
                f"(SELECT coalesce(max(orden), 0) + 1 FROM {B}.canal)), true, now(), :a "
                f"WHERE NOT EXISTS (SELECT 1 FROM {B}.canal "
                "WHERE lower(nombre) = lower(CAST(:n AS varchar)))"
            ).bindparams(n=nombre, c=credito, l=libro, a=AUTOR)
        )


def downgrade() -> None:
    # Los canales agregados se quitan solo si nadie los usó ni los editó.
    op.execute(
        sa.text(
            f"DELETE FROM {B}.canal c WHERE c.nombre = ANY(:n) AND c.actualizado_por = :a "
            f"AND NOT EXISTS (SELECT 1 FROM {B}.grupo g WHERE g.canal_id = c.id) "
            f"AND NOT EXISTS (SELECT 1 FROM {B}.movimiento m WHERE m.canal_id = c.id)"
        ).bindparams(
            sa.bindparam("n", [n for n, _, _ in NUEVOS], type_=sa.ARRAY(sa.String)), a=AUTOR
        )
    )
    op.drop_constraint(op.f("ck_grupo_es_comision"), "grupo", schema=B, type_="check")
    op.drop_column("grupo", "es_comision", schema=B)
    op.drop_constraint(op.f("ck_canal_porcentaje"), "canal", schema=B, type_="check")
    op.drop_column("canal", "porcentaje", schema=B)
