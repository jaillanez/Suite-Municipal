"""Auditoría: esquema y tabla de eventos de solo agregado.

Revision ID: 0001_auditoria
Revises:
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_auditoria"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS auditoria")
    op.create_table(
        "evento",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ocurrido_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.String(length=120), nullable=False),
        sa.Column("accion", sa.String(length=80), nullable=False),
        sa.Column("entidad", sa.String(length=80), nullable=False),
        sa.Column("entidad_id", sa.String(length=80), nullable=True),
        sa.Column(
            "datos",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evento")),
        schema="auditoria",
    )
    op.create_index("ix_evento_entidad", "evento", ["entidad", "entidad_id"], schema="auditoria")
    op.create_index(
        op.f("ix_auditoria_evento_ocurrido_en"), "evento", ["ocurrido_en"], schema="auditoria"
    )
    op.create_index(
        op.f("ix_auditoria_evento_actor_id"), "evento", ["actor_id"], schema="auditoria"
    )

    # Solo agregado: ni UPDATE ni DELETE, aunque lo intente el dueño de la tabla.
    op.execute(
        """
        CREATE FUNCTION auditoria.impedir_cambios() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'auditoria.evento es de solo agregado';
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER evento_solo_agregado
        BEFORE UPDATE OR DELETE ON auditoria.evento
        FOR EACH ROW EXECUTE FUNCTION auditoria.impedir_cambios()
        """
    )
    op.execute(
        """
        CREATE TRIGGER evento_sin_truncate
        BEFORE TRUNCATE ON auditoria.evento
        FOR EACH STATEMENT EXECUTE FUNCTION auditoria.impedir_cambios()
        """
    )

    # El rol de la aplicación solo puede leer e insertar.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA auditoria TO {ROL_APP};
                REVOKE ALL ON auditoria.evento FROM {ROL_APP};
                GRANT SELECT, INSERT ON auditoria.evento TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE auditoria.evento")
    op.execute("DROP FUNCTION auditoria.impedir_cambios()")
    op.execute("DROP SCHEMA auditoria")
