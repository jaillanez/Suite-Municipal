"""Proveedores: rubros, inscripciones, rubros por proveedor y archivos presentados.

Revision ID: 0004_proveedores_inscripcion
Revises: 0003_proveedores_documentos
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_proveedores_inscripcion"
down_revision: str | None = "0003_proveedores_documentos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "rubro",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rubro")),
        schema="proveedores",
    )
    op.create_index(
        "uq_rubro_nombre", "rubro", [sa.text("lower(nombre)")], unique=True, schema="proveedores"
    )

    op.create_table(
        "proveedor",
        sa.Column("id", UUID, nullable=False),
        sa.Column("cuit", sa.String(11), nullable=False),
        sa.Column("razon_social", sa.String(200), nullable=False),
        sa.Column("nombre_fantasia", sa.String(200), nullable=False),
        sa.Column("domicilio_fiscal", sa.String(200), nullable=False),
        sa.Column("localidad", sa.String(100), nullable=False),
        sa.Column("provincia", sa.String(60), nullable=False),
        sa.Column("codigo_postal", sa.String(8), nullable=False),
        sa.Column("telefono", sa.String(30), nullable=False),
        sa.Column("email", sa.String(200), nullable=False),
        sa.Column("condicion_iva", sa.String(40), nullable=False),
        sa.Column("ingresos_brutos", sa.String(30), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False),
        sa.Column("motivo_estado", sa.Text(), nullable=False, server_default=""),
        sa.Column("presentada_en", TS, nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("enlace_hash", sa.String(64), nullable=False),
        sa.Column("enlace_vence_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proveedor")),
        sa.UniqueConstraint("cuit", name=op.f("uq_proveedor_cuit")),
        sa.UniqueConstraint("enlace_hash", name=op.f("uq_proveedor_enlace_hash")),
        sa.CheckConstraint(
            "estado IN ('presentada', 'observada', 'inscripto', 'rechazada', 'suspendido')",
            name=op.f("ck_proveedor_estado_valido"),
        ),
        sa.CheckConstraint("cuit ~ '^[0-9]{11}$'", name=op.f("ck_proveedor_cuit_digitos")),
        schema="proveedores",
    )
    op.create_index("ix_proveedor_estado", "proveedor", ["estado"], schema="proveedores")

    op.create_table(
        "proveedor_rubro",
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("rubro_id", UUID, nullable=False),
        sa.ForeignKeyConstraint(
            ["proveedor_id"],
            ["proveedores.proveedor.id"],
            name=op.f("fk_proveedor_rubro_proveedor_id_proveedor"),
        ),
        sa.ForeignKeyConstraint(
            ["rubro_id"], ["proveedores.rubro.id"], name=op.f("fk_proveedor_rubro_rubro_id_rubro")
        ),
        sa.PrimaryKeyConstraint("proveedor_id", "rubro_id", name=op.f("pk_proveedor_rubro")),
        schema="proveedores",
    )

    op.create_table(
        "archivo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("documento_id", UUID, nullable=False),
        sa.Column("nombre_archivo", sa.String(150), nullable=False),
        sa.Column("tipo", sa.String(40), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        sa.Column("vencimiento", sa.Date(), nullable=True),
        sa.Column("vigente", sa.Boolean(), nullable=False),
        sa.Column("subido_en", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["proveedor_id"],
            ["proveedores.proveedor.id"],
            name=op.f("fk_archivo_proveedor_id_proveedor"),
        ),
        sa.ForeignKeyConstraint(
            ["documento_id"],
            ["proveedores.documento_requerido.id"],
            name=op.f("fk_archivo_documento_id_documento_requerido"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_archivo")),
        schema="proveedores",
    )
    op.create_index(
        "ix_archivo_proveedor", "archivo", ["proveedor_id", "vigente"], schema="proveedores"
    )

    # La app no borra inscripciones ni archivos (quedan como historial). Solo los rubros de un
    # proveedor se reemplazan al corregir la inscripción.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON proveedores.rubro TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON proveedores.proveedor TO {ROL_APP};
                GRANT SELECT, INSERT, DELETE ON proveedores.proveedor_rubro TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON proveedores.archivo TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE proveedores.archivo")
    op.execute("DROP TABLE proveedores.proveedor_rubro")
    op.execute("DROP TABLE proveedores.proveedor")
    op.execute("DROP TABLE proveedores.rubro")
