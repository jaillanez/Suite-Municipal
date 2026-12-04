"""Libro banco importado del sistema anterior: dos tipos de movimiento y un origen nuevos.

Los movimientos del Excel que exporta el sistema que usa hoy Tesorería entran como «Ingreso del
libro banco anterior» (Debe) o «Egreso del libro banco anterior» (Haber), con origen «importado».

Revision ID: 0016_libro_anterior
Revises: 0015_vinculos_contables
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0016_libro_anterior"
down_revision: str | None = "0015_vinculos_contables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
TIPOS = (
    "transferencia_recibida",
    "deposito",
    "credito_bancario",
    "pago",
    "debito_bancario",
    "transferencia_salida",
    "transferencia_entrada",
    "cheque_anterior",
)
NUEVOS_TIPOS = ("ingreso_anterior", "egreso_anterior")
ORIGENES = ("manual", "pago", "caja", "extracto", "transferencia")


def _lista(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


def _restricciones(tipos: tuple[str, ...], origenes: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_movimiento_tipo"), "movimiento", schema=B, type_="check")
    op.drop_constraint(op.f("ck_movimiento_origen"), "movimiento", schema=B, type_="check")
    op.create_check_constraint(
        op.f("ck_movimiento_tipo"), "movimiento", f"tipo IN ({_lista(tipos)})", schema=B
    )
    op.create_check_constraint(
        op.f("ck_movimiento_origen"), "movimiento", f"origen IN ({_lista(origenes)})", schema=B
    )


def upgrade() -> None:
    _restricciones(TIPOS + NUEVOS_TIPOS, (*ORIGENES, "importado"))
    op.create_index(
        "ix_movimiento_importado",
        "movimiento",
        ["cuenta_id", "fecha"],
        schema=B,
        postgresql_where="origen = 'importado'",
    )


def downgrade() -> None:
    # No se borran datos: si ya hay movimientos importados, la vuelta atrás se frena y avisa.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM {B}.movimiento WHERE origen = 'importado') THEN
                RAISE EXCEPTION 'Hay movimientos importados del libro anterior: '
                    'revisarlos y borrarlos a mano antes de volver atrás.';
            END IF;
        END
        $$
        """
    )
    op.drop_index("ix_movimiento_importado", "movimiento", schema=B)
    _restricciones(TIPOS, ORIGENES)
