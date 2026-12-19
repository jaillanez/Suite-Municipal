"""Conciliación: parejas casi iguales y cobros por canal por total del mes (19/12/2026).

- ``configuracion.tolerancia_importe``: hasta cuánto pueden diferir una pareja «casi igual»
  (por defecto $ 1).
- ``canal.frases_libro``: cómo figuran los cobros del canal en el libro banco. Se completan
  las de los canales de fábrica con los textos del libro del sistema anterior (cta 640, 2026).
- ``grupo.canal_id`` y ``grupo.diferencia``: un canal conciliado por el total del mes, con la
  diferencia libro − banco (cobrado y todavía no acreditado, o comisión descontada).
- ``extracto.diferencias_canal``: lo acumulado de esas diferencias al cerrar, para reimprimir.
- Tipos de movimiento ``ajuste_ingreso`` y ``ajuste_egreso``: la diferencia de una pareja casi
  igual, registrada en el libro al conciliarla.

Revision ID: 0049_conciliacion_canal
Revises: 0048_correo_carpetas
Create Date: 2026-12-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0049_conciliacion_canal"
down_revision: str | None = "0048_correo_carpetas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
IMPORTE = sa.Numeric(18, 2)
TIPOS = (
    "transferencia_recibida",
    "deposito",
    "credito_bancario",
    "pago",
    "debito_bancario",
    "transferencia_salida",
    "transferencia_entrada",
    "cheque_anterior",
    "ingreso_anterior",
    "egreso_anterior",
    "recaudacion",
    "comision_recaudacion",
    "colector",
)
AJUSTES = ("ajuste_ingreso", "ajuste_egreso")

# Textos del libro banco del sistema anterior (columna Proveedor), por canal de fábrica.
LIBRO = {
    "Plus Pago (botón de pago)": "PLUS PAGO; PLUS PAGOS",
    "Recaudación Banco San Juan (Rentas)": "RECAUD.BSJ",
    "Pago Fácil": "RECAUD.PAGO FACIL",
    "Rapipago": "RECAUD.RAPI PAGO",
    "Red Link": "RECAUD.RED LINK",
}


def _tipos(tipos: tuple[str, ...]) -> None:
    lista = ", ".join(f"'{t}'" for t in tipos)
    op.drop_constraint(op.f("ck_movimiento_tipo"), "movimiento", schema=B, type_="check")
    op.create_check_constraint(
        op.f("ck_movimiento_tipo"), "movimiento", f"tipo IN ({lista})", schema=B
    )


def upgrade() -> None:
    _tipos((*TIPOS, *AJUSTES))
    op.add_column(
        "configuracion",
        sa.Column("tolerancia_importe", IMPORTE, nullable=False, server_default="1.00"),
        schema=B,
    )
    op.add_column(
        "canal",
        sa.Column("frases_libro", sa.String(500), nullable=False, server_default=""),
        schema=B,
    )
    for nombre, frase in LIBRO.items():
        op.execute(
            sa.text(
                f"UPDATE {B}.canal SET frases_libro = :f WHERE nombre = :n AND frases_libro = ''"
            ).bindparams(f=frase, n=nombre)
        )
    op.add_column(
        "grupo",
        sa.Column(
            "canal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{B}.canal.id", name="fk_grupo_canal"),
            nullable=True,
        ),
        schema=B,
    )
    op.add_column("grupo", sa.Column("diferencia", IMPORTE, nullable=True), schema=B)
    op.add_column("extracto", sa.Column("diferencias_canal", IMPORTE, nullable=True), schema=B)


def downgrade() -> None:
    op.execute(
        sa.text(f"DELETE FROM {B}.movimiento WHERE tipo IN ('ajuste_ingreso', 'ajuste_egreso')")
    )
    _tipos(TIPOS)
    op.drop_column("extracto", "diferencias_canal", schema=B)
    op.drop_column("grupo", "diferencia", schema=B)
    op.drop_constraint("fk_grupo_canal", "grupo", schema=B, type_="foreignkey")
    op.drop_column("grupo", "canal_id", schema=B)
    op.drop_column("canal", "frases_libro", schema=B)
    op.drop_column("configuracion", "tolerancia_importe", schema=B)
