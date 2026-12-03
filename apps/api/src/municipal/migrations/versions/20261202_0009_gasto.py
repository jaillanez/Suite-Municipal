"""Gasto: imputación preventiva, factibilidad, intervención de Auditoría, dictamen y decreto.

Revision ID: 0009_gasto
Revises: 0008_compras
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_gasto"
down_revision: str | None = "0008_compras"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
G = "gasto"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
CARGA = "Carga inicial (expediente 8192-D-2026)"


def _oficina(columna: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], ["expedientes.oficina.codigo"], name=op.f(f"fk_configuracion_{columna}_oficina")
    )


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {G}")

    configuracion = op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("oficina_contaduria", sa.String(12), nullable=False),
        sa.Column("oficina_hacienda", sa.String(12), nullable=False),
        sa.Column("oficina_auditoria", sa.String(12), nullable=False),
        sa.Column("oficina_legal", sa.String(12), nullable=False),
        sa.Column("oficina_intendencia", sa.String(12), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuracion")),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_una_fila")),
        _oficina("oficina_contaduria"),
        _oficina("oficina_hacienda"),
        _oficina("oficina_auditoria"),
        _oficina("oficina_legal"),
        _oficina("oficina_intendencia"),
        schema=G,
    )

    formas = op.create_table(
        "forma_contratacion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("activa", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forma_contratacion")),
        sa.UniqueConstraint("nombre", name=op.f("uq_forma_contratacion_nombre")),
        schema=G,
    )

    op.create_table(
        "numerador",
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("anio", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("tipo", "anio", name=op.f("pk_numerador")),
        sa.CheckConstraint(
            "tipo IN ('preventiva', 'intervencion')", name=op.f("ck_numerador_tipo")
        ),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_numerador_ultimo_positivo")),
        schema=G,
    )

    op.create_table(
        "afectado_previo",
        sa.Column("partida_codigo", sa.String(11), nullable=False),
        sa.Column("anio", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("partida_codigo", "anio", name=op.f("pk_afectado_previo")),
        sa.ForeignKeyConstraint(
            ["partida_codigo"],
            ["contabilidad.partida.codigo"],
            name=op.f("fk_afectado_previo_partida_codigo_partida"),
        ),
        sa.CheckConstraint("importe >= 0", name=op.f("ck_afectado_previo_no_negativo")),
        schema=G,
    )

    op.create_table(
        "preventiva",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("expediente_id", UUID, nullable=False),
        sa.Column("pedido_id", UUID, nullable=False),
        sa.Column("forma_contratacion", sa.String(120), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("anulada", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False, server_default=""),
        sa.Column("anulada_por", sa.String(120), nullable=True),
        sa.Column("anulada_en", TS, nullable=True),
        sa.Column("factibilidad_por", sa.String(120), nullable=True),
        sa.Column("factibilidad_en", TS, nullable=True),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_preventiva")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_preventiva_numero")),
        sa.ForeignKeyConstraint(
            ["expediente_id"],
            ["expedientes.expediente.id"],
            name=op.f("fk_preventiva_expediente_id_expediente"),
        ),
        sa.ForeignKeyConstraint(
            ["pedido_id"], ["compras.pedido.id"], name=op.f("fk_preventiva_pedido_id_pedido")
        ),
        sa.CheckConstraint("importe > 0", name=op.f("ck_preventiva_importe_positivo")),
        sa.CheckConstraint("numero > 0", name=op.f("ck_preventiva_numero_positivo")),
        schema=G,
    )
    # A lo sumo una preventiva vigente por pedido: para cambiarla se anula y se hace otra.
    op.create_index(
        "uq_preventiva_vigente_por_pedido",
        "preventiva",
        ["pedido_id"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulada"),
    )

    op.create_table(
        "preventiva_linea",
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("partida_codigo", sa.String(11), nullable=False),
        sa.Column("saldo_previo", IMPORTE, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.PrimaryKeyConstraint(
            "preventiva_id", "partida_codigo", name=op.f("pk_preventiva_linea")
        ),
        sa.ForeignKeyConstraint(
            ["preventiva_id"],
            [f"{G}.preventiva.id"],
            name=op.f("fk_preventiva_linea_preventiva_id_preventiva"),
        ),
        sa.ForeignKeyConstraint(
            ["partida_codigo"],
            ["contabilidad.partida.codigo"],
            name=op.f("fk_preventiva_linea_partida_codigo_partida"),
        ),
        sa.CheckConstraint("importe > 0", name=op.f("ck_preventiva_linea_importe_positivo")),
        schema=G,
    )
    op.create_index("ix_preventiva_linea_partida", "preventiva_linea", ["partida_codigo"], schema=G)

    op.create_table(
        "intervencion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("caracter", sa.String(20), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("resultado", sa.String(30), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_intervencion")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_intervencion_numero")),
        sa.ForeignKeyConstraint(
            ["preventiva_id"],
            [f"{G}.preventiva.id"],
            name=op.f("fk_intervencion_preventiva_id_preventiva"),
        ),
        sa.CheckConstraint("caracter IN ('preventiva')", name=op.f("ck_intervencion_caracter")),
        sa.CheckConstraint(
            "resultado IN ('favorable', 'favorable_salvedades', 'observada')",
            name=op.f("ck_intervencion_resultado"),
        ),
        schema=G,
    )

    op.create_table(
        "dictamen",
        sa.Column("id", UUID, nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("conforme", sa.Boolean(), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dictamen")),
        sa.ForeignKeyConstraint(
            ["preventiva_id"],
            [f"{G}.preventiva.id"],
            name=op.f("fk_dictamen_preventiva_id_preventiva"),
        ),
        schema=G,
    )

    op.create_table(
        "decreto",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decreto")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_decreto_numero")),
        sa.UniqueConstraint("preventiva_id", name=op.f("uq_decreto_preventiva_id")),
        sa.ForeignKeyConstraint(
            ["preventiva_id"],
            [f"{G}.preventiva.id"],
            name=op.f("fk_decreto_preventiva_id_preventiva"),
        ),
        sa.CheckConstraint("numero > 0", name=op.f("ck_decreto_numero_positivo")),
        schema=G,
    )

    # Oficinas sembradas en la etapa 6; se cambian desde Configuración.
    ahora = datetime.now(UTC)
    op.bulk_insert(
        configuracion,
        [
            {
                "id": 1,
                "oficina_contaduria": "CONT",
                "oficina_hacienda": "SHAC",
                "oficina_auditoria": "AUD",
                "oficina_legal": "LEG",
                "oficina_intendencia": "INT",
                "actualizado_en": ahora,
                "actualizado_por": CARGA,
            }
        ],
    )
    # La única forma de contratación que aparece en el expediente real; el resto la carga el
    # municipio según su normativa.
    op.bulk_insert(
        formas,
        [
            {
                "id": uuid4(),
                "nombre": "Compra Directa General",
                "activa": True,
                "actualizado_en": ahora,
                "actualizado_por": CARGA,
            }
        ],
    )

    # Lo emitido no se modifica ni se borra: la preventiva solo se anula (o recibe la
    # factibilidad); intervenciones, dictámenes y decretos solo se agregan.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {G} TO {ROL_APP};
                REVOKE ALL ON ALL TABLES IN SCHEMA {G} FROM {ROL_APP};
                GRANT SELECT, UPDATE ON {G}.configuracion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {G}.forma_contratacion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {G}.numerador TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {G}.afectado_previo TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {G}.preventiva TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.preventiva_linea TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.intervencion TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.dictamen TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.decreto TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    for tabla in (
        "decreto",
        "dictamen",
        "intervencion",
        "preventiva_linea",
        "preventiva",
        "afectado_previo",
        "numerador",
        "forma_contratacion",
        "configuracion",
    ):
        op.execute(f"DROP TABLE {G}.{tabla}")
    op.execute(f"DROP SCHEMA {G}")
