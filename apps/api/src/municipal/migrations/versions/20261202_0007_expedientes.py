"""Expedientes: oficinas, integrantes, carátulas, actuaciones foliadas, adjuntos y pases.

Revision ID: 0007_expedientes
Revises: 0006_presupuesto
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_expedientes"
down_revision: str | None = "0006_presupuesto"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
E = "expedientes"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)

# Oficinas que intervienen en el expediente real 8192-D-2026 (compra directa, fotos del
# 02/12/2026). Son un punto de partida: el municipio las corrige y agrega las que falten
# (por ejemplo, Mesa de Entradas) desde Expedientes → Oficinas.
OFICINAS_INICIALES = [
    ("INT", "Intendencia"),
    ("SGOB", "Secretaría de Gobierno"),
    ("SHAC", "Secretaría de Hacienda"),
    ("COMP", "Dirección de Compras"),
    ("SUM", "Oficina de Suministro"),
    ("CONT", "Contaduría"),
    ("AUD", "Auditoría Municipal"),
    ("LEG", "Asesoría Letrada"),
    ("TES", "Tesorería Municipal"),
    ("EDU", "Dirección de Educación, Empleo y Juventud"),
]


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {E}")

    oficina = op.create_table(
        "oficina",
        sa.Column("codigo", sa.String(12), nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("activa", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("codigo", name=op.f("pk_oficina")),
        sa.CheckConstraint("codigo ~ '^[A-Z0-9]{2,12}$'", name=op.f("ck_oficina_codigo_valido")),
        schema=E,
    )
    op.create_index(
        "uq_oficina_nombre", "oficina", [sa.text("lower(nombre)")], unique=True, schema=E
    )

    op.create_table(
        "integrante",
        sa.Column("id", UUID, nullable=False),
        sa.Column("oficina_codigo", sa.String(12), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("nombre", sa.String(160), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_integrante")),
        sa.ForeignKeyConstraint(
            ["oficina_codigo"],
            [f"{E}.oficina.codigo"],
            name=op.f("fk_integrante_oficina_codigo_oficina"),
        ),
        sa.UniqueConstraint("oficina_codigo", "email", name=op.f("uq_integrante_oficina_email")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_integrante_email_minusculas")),
        schema=E,
    )
    op.create_index("ix_integrante_email", "integrante", ["email"], schema=E)

    op.create_table(
        "expediente",
        sa.Column("id", UUID, nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("letra", sa.String(3), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("asunto", sa.String(500), nullable=False),
        sa.Column("fecha_caratula", sa.Date(), nullable=False),
        sa.Column("oficina_iniciadora", sa.String(12), nullable=False),
        sa.Column("oficina_actual", sa.String(12), nullable=False),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("fojas_iniciales", sa.Integer(), nullable=False),
        sa.Column("ultimo_folio", sa.Integer(), nullable=False),
        sa.Column("cantidad_actuaciones", sa.Integer(), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expediente")),
        sa.UniqueConstraint("numero", "letra", "anio", name=op.f("uq_expediente_numero")),
        sa.ForeignKeyConstraint(
            ["oficina_iniciadora"],
            [f"{E}.oficina.codigo"],
            name=op.f("fk_expediente_oficina_iniciadora_oficina"),
        ),
        sa.ForeignKeyConstraint(
            ["oficina_actual"],
            [f"{E}.oficina.codigo"],
            name=op.f("fk_expediente_oficina_actual_oficina"),
        ),
        sa.CheckConstraint(
            "estado IN ('en_oficina', 'en_pase', 'archivado')", name=op.f("ck_expediente_estado")
        ),
        sa.CheckConstraint("numero > 0", name=op.f("ck_expediente_numero_positivo")),
        sa.CheckConstraint(
            "ultimo_folio >= fojas_iniciales AND fojas_iniciales >= 0",
            name=op.f("ck_expediente_folios"),
        ),
        schema=E,
    )
    op.create_index(
        "ix_expediente_oficina_estado", "expediente", ["oficina_actual", "estado"], schema=E
    )
    op.create_index("ix_expediente_actualizado", "expediente", ["actualizado_en"], schema=E)

    op.create_table(
        "actuacion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("expediente_id", UUID, nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("tipo", sa.String(12), nullable=False),
        sa.Column("oficina_codigo", sa.String(12), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("fojas", sa.Integer(), nullable=False),
        sa.Column("folio_desde", sa.Integer(), nullable=True),
        sa.Column("folio_hasta", sa.Integer(), nullable=True),
        sa.Column("autor_id", sa.String(80), nullable=False),
        sa.Column("autor_nombre", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_actuacion")),
        sa.ForeignKeyConstraint(
            ["expediente_id"],
            [f"{E}.expediente.id"],
            name=op.f("fk_actuacion_expediente_id_expediente"),
        ),
        sa.ForeignKeyConstraint(
            ["oficina_codigo"],
            [f"{E}.oficina.codigo"],
            name=op.f("fk_actuacion_oficina_codigo_oficina"),
        ),
        sa.UniqueConstraint("expediente_id", "orden", name=op.f("uq_actuacion_expediente_orden")),
        sa.CheckConstraint(
            "tipo IN ('nota', 'pase', 'archivo', 'desarchivo')", name=op.f("ck_actuacion_tipo")
        ),
        sa.CheckConstraint(
            "(fojas = 0 AND folio_desde IS NULL AND folio_hasta IS NULL) OR "
            "(fojas > 0 AND folio_hasta - folio_desde + 1 = fojas)",
            name=op.f("ck_actuacion_folios"),
        ),
        schema=E,
    )

    op.create_table(
        "adjunto",
        sa.Column("id", UUID, nullable=False),
        sa.Column("actuacion_id", UUID, nullable=False),
        sa.Column("expediente_id", UUID, nullable=False),
        sa.Column("nombre_archivo", sa.String(150), nullable=False),
        sa.Column("tipo", sa.String(40), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        sa.Column("subido_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_adjunto")),
        sa.ForeignKeyConstraint(
            ["actuacion_id"],
            [f"{E}.actuacion.id"],
            name=op.f("fk_adjunto_actuacion_id_actuacion"),
        ),
        sa.ForeignKeyConstraint(
            ["expediente_id"],
            [f"{E}.expediente.id"],
            name=op.f("fk_adjunto_expediente_id_expediente"),
        ),
        schema=E,
    )
    op.create_index("ix_adjunto_actuacion", "adjunto", ["actuacion_id"], schema=E)

    op.create_table(
        "pase",
        sa.Column("id", UUID, nullable=False),
        sa.Column("expediente_id", UUID, nullable=False),
        sa.Column("actuacion_id", UUID, nullable=False),
        sa.Column("desde_oficina", sa.String(12), nullable=False),
        sa.Column("hacia_oficina", sa.String(12), nullable=False),
        sa.Column("enviado_en", TS, nullable=False),
        sa.Column("enviado_por", sa.String(120), nullable=False),
        sa.Column("recibido_en", TS, nullable=True),
        sa.Column("recibido_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pase")),
        sa.ForeignKeyConstraint(
            ["expediente_id"], [f"{E}.expediente.id"], name=op.f("fk_pase_expediente_id_expediente")
        ),
        sa.ForeignKeyConstraint(
            ["actuacion_id"], [f"{E}.actuacion.id"], name=op.f("fk_pase_actuacion_id_actuacion")
        ),
        sa.ForeignKeyConstraint(
            ["desde_oficina"], [f"{E}.oficina.codigo"], name=op.f("fk_pase_desde_oficina_oficina")
        ),
        sa.ForeignKeyConstraint(
            ["hacia_oficina"], [f"{E}.oficina.codigo"], name=op.f("fk_pase_hacia_oficina_oficina")
        ),
        sa.CheckConstraint(
            "desde_oficina <> hacia_oficina", name=op.f("ck_pase_oficinas_distintas")
        ),
        sa.CheckConstraint(
            "recibido_en IS NULL OR anulado_en IS NULL", name=op.f("ck_pase_recibido_o_anulado")
        ),
        schema=E,
    )
    # A lo sumo un pase pendiente por expediente.
    op.create_index(
        "uq_pase_pendiente",
        "pase",
        ["expediente_id"],
        unique=True,
        schema=E,
        postgresql_where=sa.text("recibido_en IS NULL AND anulado_en IS NULL"),
    )
    op.create_index("ix_pase_hacia", "pase", ["hacia_oficina"], schema=E)

    momento = datetime(2026, 12, 2, tzinfo=UTC)
    op.bulk_insert(
        oficina,
        [
            {
                "codigo": c,
                "nombre": n,
                "activa": True,
                "actualizado_en": momento,
                "actualizado_por": "Carga inicial (expediente 8192-D-2026)",
            }
            for c, n in OFICINAS_INICIALES
        ],
    )

    # Las actuaciones y sus adjuntos no se modifican ni se borran: son las fojas del expediente.
    # Nada se borra desde la app; la recepción y la anulación de un pase son actualizaciones.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {E} TO {ROL_APP};
                REVOKE ALL ON ALL TABLES IN SCHEMA {E} FROM {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {E}.oficina TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {E}.integrante TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {E}.expediente TO {ROL_APP};
                GRANT SELECT, INSERT ON {E}.actuacion TO {ROL_APP};
                GRANT SELECT, INSERT ON {E}.adjunto TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {E}.pase TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TABLE {E}.pase")
    op.execute(f"DROP TABLE {E}.adjunto")
    op.execute(f"DROP TABLE {E}.actuacion")
    op.execute(f"DROP TABLE {E}.expediente")
    op.execute(f"DROP TABLE {E}.integrante")
    op.execute(f"DROP TABLE {E}.oficina")
    op.execute(f"DROP SCHEMA {E}")
