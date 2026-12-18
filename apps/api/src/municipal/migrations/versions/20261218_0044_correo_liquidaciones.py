"""Correo de liquidaciones y su bandeja de revisión (18/12/2026).

- ``bancos.correo_config``: una sola fila con el buzón IMAP (servidor, usuario, contraseña
  CIFRADA con la clave del servidor), las frases que reconocen las liquidaciones, la hora de la
  lectura diaria y el estado de la última lectura.
- ``bancos.correo_mensaje``: cada correo traído, pendiente de revisión, revisado o descartado.
- ``bancos.correo_adjunto``: sus adjuntos (PDF, Excel, CSV…; hasta 10 MB cada uno).

Ver `bancos/domain/correo.py`.

Revision ID: 0044_correo_liquidaciones
Revises: 0043_parte_transferencias
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0044_correo_liquidaciones"
down_revision: str | None = "0043_parte_transferencias"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "correo_config",
        sa.Column("id", sa.SmallInteger, primary_key=True),
        sa.Column("servidor", sa.String(200), nullable=False, server_default=""),
        sa.Column("puerto", sa.Integer, nullable=False, server_default="993"),
        sa.Column("usuario", sa.String(200), nullable=False, server_default=""),
        sa.Column("clave_cifrada", sa.Text, nullable=False, server_default=""),
        sa.Column("carpeta", sa.String(100), nullable=False, server_default="INBOX"),
        sa.Column("frases", sa.Text, nullable=False, server_default=""),
        sa.Column("hora", sa.Time, nullable=False, server_default="07:00"),
        sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("uidvalidity", sa.BigInteger, nullable=True),
        sa.Column("ultimo_uid", sa.BigInteger, nullable=True),
        sa.Column("ultima_lectura_en", TS, nullable=True),
        sa.Column("ultimo_dia_programado", sa.Date, nullable=True),
        sa.Column("ultimo_resultado", sa.Text, nullable=False, server_default=""),
        sa.Column("ultimo_ok", sa.Boolean, nullable=True),
        sa.Column("actualizado_en", TS, nullable=True),
        sa.Column("actualizado_por", sa.String(120), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_correo_config_una")),
        sa.CheckConstraint("puerto BETWEEN 1 AND 65535", name=op.f("ck_correo_config_puerto")),
        schema=B,
    )
    op.execute(f"INSERT INTO {B}.correo_config (id) VALUES (1)")
    op.create_table(
        "correo_mensaje",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("message_id", sa.String(300), nullable=False, unique=True),
        sa.Column("uid", sa.BigInteger, nullable=False),
        sa.Column("remitente", sa.String(300), nullable=False),
        sa.Column("asunto", sa.String(500), nullable=False),
        sa.Column("recibido_en", TS, nullable=True),
        sa.Column("texto", sa.Text, nullable=False, server_default=""),
        sa.Column("omitidos", sa.Text, nullable=False, server_default=""),
        sa.Column("estado", sa.String(20), nullable=False, server_default="pendiente"),
        sa.Column("nota", sa.String(500), nullable=False, server_default=""),
        sa.Column("leido_en", TS, nullable=False),
        sa.Column("revisado_por", sa.String(120), nullable=True),
        sa.Column("revisado_en", TS, nullable=True),
        sa.CheckConstraint(
            "estado IN ('pendiente', 'revisado', 'descartado')",
            name=op.f("ck_correo_mensaje_estado"),
        ),
        schema=B,
    )
    op.create_index("ix_correo_mensaje_estado", "correo_mensaje", ["estado", "leido_en"], schema=B)
    op.create_table(
        "correo_adjunto",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "mensaje_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{B}.correo_mensaje.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("nombre", sa.String(255), nullable=False),
        sa.Column("tipo", sa.String(100), nullable=False),
        sa.Column("tamanio", sa.Integer, nullable=False),
        sa.Column("contenido", sa.LargeBinary, nullable=False),
        schema=B,
    )
    op.create_index("ix_correo_adjunto_mensaje", "correo_adjunto", ["mensaje_id"], schema=B)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, UPDATE ON {B}.correo_config TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {B}.correo_mensaje TO {ROL_APP};
                GRANT SELECT, INSERT ON {B}.correo_adjunto TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM {B}.correo_mensaje) THEN
                RAISE EXCEPTION 'Hay correos en la bandeja: revisarlos antes de volver atrás.';
            END IF;
        END
        $$
        """
    )
    op.drop_index("ix_correo_adjunto_mensaje", "correo_adjunto", schema=B)
    op.drop_table("correo_adjunto", schema=B)
    op.drop_index("ix_correo_mensaje_estado", "correo_mensaje", schema=B)
    op.drop_table("correo_mensaje", schema=B)
    op.drop_table("correo_config", schema=B)
