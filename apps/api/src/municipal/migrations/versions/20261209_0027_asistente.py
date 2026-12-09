"""Asistente de IA de los expedientes: configuración y registro de sugerencias.

- `configuracion` (fila única): si el asistente está activo, en qué oficinas (vacío = todas), el
  tope de gasto mensual en dólares y los precios del servicio por millón de unidades de texto
  (para estimar el gasto), y a partir de cuántos días avisar que un expediente está parado
  (vacío = sin aviso). Arranca APAGADO: lo activa un administrador desde Configuración.
- `sugerencia`: cada pedido al servicio de IA, con lo que devolvió y lo que hizo la persona
  (aceptada, editada o descartada). No se borra; la aplicación solo puede completar el resultado.
  No guarda el texto enviado: solo cuántos caracteres y cuántos datos personales se ocultaron.

Revision ID: 0027_asistente
Revises: 0026_letra_oficina
Create Date: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0027_asistente"
down_revision: str | None = "0026_letra_oficina"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

A = "asistente"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {A}")
    op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("oficinas", postgresql.ARRAY(sa.String(12)), nullable=False),
        sa.Column("tope_mensual_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("precio_entrada_usd", sa.Numeric(10, 4), nullable=False),
        sa.Column("precio_salida_usd", sa.Numeric(10, 4), nullable=False),
        sa.Column("dias_parado", sa.Integer(), nullable=True),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuracion")),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_unica")),
        sa.CheckConstraint("tope_mensual_usd >= 0", name=op.f("ck_configuracion_tope")),
        sa.CheckConstraint(
            "precio_entrada_usd >= 0 AND precio_salida_usd >= 0",
            name=op.f("ck_configuracion_precios"),
        ),
        sa.CheckConstraint(
            "dias_parado IS NULL OR dias_parado BETWEEN 1 AND 365",
            name=op.f("ck_configuracion_dias_parado"),
        ),
        schema=A,
    )
    op.create_table(
        "sugerencia",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expediente_id", postgresql.UUID(as_uuid=True), nullable=False),
        # resumen | actuacion | pase
        sa.Column("tipo", sa.String(12), nullable=False),
        sa.Column("oficina", sa.String(12), nullable=True),
        sa.Column("usuario_id", sa.String(200), nullable=False),
        sa.Column("usuario_nombre", sa.String(120), nullable=False),
        sa.Column("instruccion", sa.Text(), nullable=False),
        sa.Column("caracteres_enviados", sa.Integer(), nullable=False),
        sa.Column("datos_ocultados", sa.Integer(), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("advertencias", postgresql.JSONB(), nullable=False),
        sa.Column("modelo", sa.String(80), nullable=False),
        sa.Column("tokens_entrada", sa.Integer(), nullable=False),
        sa.Column("tokens_salida", sa.Integer(), nullable=False),
        sa.Column("costo_usd", sa.Numeric(12, 6), nullable=False),
        # sugerida | aceptada | editada | descartada
        sa.Column("resultado", sa.String(12), nullable=False),
        sa.Column("texto_final", sa.Text(), nullable=True),
        sa.Column("resuelta_en", TS, nullable=True),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sugerencia")),
        sa.ForeignKeyConstraint(
            ["expediente_id"],
            ["expedientes.expediente.id"],
            name=op.f("fk_sugerencia_expediente_id_expediente"),
        ),
        sa.CheckConstraint(
            "tipo IN ('resumen', 'actuacion', 'pase')", name=op.f("ck_sugerencia_tipo")
        ),
        sa.CheckConstraint(
            "resultado IN ('sugerida', 'aceptada', 'editada', 'descartada')",
            name=op.f("ck_sugerencia_resultado"),
        ),
        sa.CheckConstraint("costo_usd >= 0", name=op.f("ck_sugerencia_costo")),
        schema=A,
    )
    op.create_index("ix_sugerencia_creada_en", "sugerencia", ["creada_en"], schema=A)
    op.create_index("ix_sugerencia_expediente", "sugerencia", ["expediente_id"], schema=A)
    # Precios de lista de DeepSeek (8/12/2026, https://api-docs.deepseek.com/quick_start/pricing):
    # se toman los más altos (deepseek-v4-pro, horario pico) para no subestimar el gasto.
    op.execute(
        f"INSERT INTO {A}.configuracion (id, activo, oficinas, tope_mensual_usd, "
        "precio_entrada_usd, precio_salida_usd, dias_parado, actualizado_en, actualizado_por) "
        "VALUES (1, false, '{}', 10.00, 1.32, 3.96, NULL, now(), 'migración')"
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {A} TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {A} TO {ROL_APP};
                REVOKE DELETE ON ALL TABLES IN SCHEMA {A} FROM {ROL_APP};
                -- De una sugerencia solo se completa lo que hizo la persona.
                REVOKE UPDATE ON {A}.sugerencia FROM {ROL_APP};
                GRANT UPDATE (resultado, texto_final, resuelta_en) ON {A}.sugerencia TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {A} CASCADE")
