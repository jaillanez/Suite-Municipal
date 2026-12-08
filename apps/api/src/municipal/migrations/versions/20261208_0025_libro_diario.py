"""Libro diario: asientos contables por partida doble, numerados por ejercicio.

- Un asiento tiene fecha, concepto y dos o más líneas; cada línea va al Debe o al Haber de una
  cuenta patrimonial imputable o de una partida (decidido el 04/12/2026: los vínculos contables
  aceptan partidas mientras no haya plan patrimonial). Debe = Haber, siempre.
- Ejercicio = año calendario de la fecha. Número correlativo por ejercicio, desde 1, con un
  contador por año bloqueado durante la transacción (igual que los expedientes).
- Un asiento registrado no se modifica ni se borra: se anula con un contraasiento (las mismas
  líneas al revés), que queda con su propio número. La base lo asegura: la aplicación solo puede
  insertar líneas y solo puede cambiar las columnas de anulación del asiento.
- Un movimiento del libro banco pasa al diario una sola vez mientras su asiento esté vigente
  (índice único parcial).

Revision ID: 0025_libro_diario
Revises: 0024_habilitaciones
Create Date: 2026-12-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0025_libro_diario"
down_revision: str | None = "0024_habilitaciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

C = "contabilidad"
ROL_APP = "municipal_app"
IMPORTE = sa.Numeric(18, 2)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "numerador_asiento",
        sa.Column("ejercicio", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("ejercicio", name=op.f("pk_numerador_asiento")),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_numerador_asiento_ultimo")),
        schema=C,
    )
    op.create_table(
        "asiento",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ejercicio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("concepto", sa.String(300), nullable=False),
        # manual | banco (desde un movimiento del libro banco) | contraasiento
        sa.Column("origen", sa.String(20), nullable=False),
        sa.Column("movimiento_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("anula_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("total", IMPORTE, nullable=False),
        sa.Column("anulado", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False, server_default=""),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asiento")),
        sa.UniqueConstraint("ejercicio", "numero", name=op.f("uq_asiento_ejercicio_numero")),
        sa.ForeignKeyConstraint(
            ["movimiento_id"],
            ["bancos.movimiento.id"],
            name=op.f("fk_asiento_movimiento_id_movimiento"),
        ),
        sa.ForeignKeyConstraint(
            ["anula_id"], [f"{C}.asiento.id"], name=op.f("fk_asiento_anula_id_asiento")
        ),
        sa.CheckConstraint(
            "origen IN ('manual', 'banco', 'contraasiento')", name=op.f("ck_asiento_origen")
        ),
        sa.CheckConstraint("total > 0", name=op.f("ck_asiento_total")),
        sa.CheckConstraint("numero > 0", name=op.f("ck_asiento_numero")),
        sa.CheckConstraint(
            "(origen = 'banco') = (movimiento_id IS NOT NULL)",
            name=op.f("ck_asiento_movimiento"),
        ),
        sa.CheckConstraint(
            "(origen = 'contraasiento') = (anula_id IS NOT NULL)",
            name=op.f("ck_asiento_anula"),
        ),
        sa.CheckConstraint(
            "origen <> 'contraasiento' OR NOT anulado", name=op.f("ck_asiento_contra_no_anulable")
        ),
        schema=C,
    )
    op.create_index("ix_asiento_fecha", "asiento", ["fecha"], schema=C)
    # Un movimiento del banco tiene a lo sumo un asiento vigente.
    op.create_index(
        "uq_asiento_movimiento_vigente",
        "asiento",
        ["movimiento_id"],
        unique=True,
        schema=C,
        postgresql_where=sa.text("movimiento_id IS NOT NULL AND NOT anulado"),
    )
    # Un asiento se anula una sola vez.
    op.create_index("uq_asiento_anula", "asiento", ["anula_id"], unique=True, schema=C)
    op.create_table(
        "asiento_linea",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asiento_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("cuenta_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("partida_codigo", sa.String(11), nullable=True),
        sa.Column("debe", IMPORTE, nullable=False),
        sa.Column("haber", IMPORTE, nullable=False),
        sa.Column("detalle", sa.String(200), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asiento_linea")),
        sa.UniqueConstraint("asiento_id", "orden", name=op.f("uq_asiento_linea_asiento_id")),
        sa.ForeignKeyConstraint(
            ["asiento_id"], [f"{C}.asiento.id"], name=op.f("fk_asiento_linea_asiento_id_asiento")
        ),
        sa.ForeignKeyConstraint(
            ["cuenta_id"], [f"{C}.cuenta.id"], name=op.f("fk_asiento_linea_cuenta_id_cuenta")
        ),
        sa.ForeignKeyConstraint(
            ["partida_codigo"],
            [f"{C}.partida.codigo"],
            name=op.f("fk_asiento_linea_partida_codigo_partida"),
        ),
        sa.CheckConstraint(
            "(cuenta_id IS NULL) <> (partida_codigo IS NULL)", name=op.f("ck_asiento_linea_cuenta")
        ),
        sa.CheckConstraint(
            "(debe > 0 AND haber = 0) OR (haber > 0 AND debe = 0)",
            name=op.f("ck_asiento_linea_lado"),
        ),
        schema=C,
    )
    op.create_index("ix_asiento_linea_cuenta", "asiento_linea", ["cuenta_id"], schema=C)
    op.create_index("ix_asiento_linea_partida", "asiento_linea", ["partida_codigo"], schema=C)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                REVOKE ALL ON {C}.numerador_asiento, {C}.asiento, {C}.asiento_linea
                    FROM {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {C}.numerador_asiento TO {ROL_APP};
                GRANT SELECT, INSERT ON {C}.asiento TO {ROL_APP};
                GRANT UPDATE (anulado, motivo_anulacion, anulado_por, anulado_en)
                    ON {C}.asiento TO {ROL_APP};
                GRANT SELECT, INSERT ON {C}.asiento_linea TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.drop_table("asiento_linea", schema=C)
    op.drop_table("asiento", schema=C)
    op.drop_table("numerador_asiento", schema=C)
