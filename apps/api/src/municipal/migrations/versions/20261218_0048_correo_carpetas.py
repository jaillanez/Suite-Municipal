"""Correo de liquidaciones: varias carpetas del buzón (18/12/2026).

El correo de rentas separa las liquidaciones en subcarpetas, una por medio de pago
(«INBOX.PAGO FACIL», «INBOX.RAPIPAGO», …). Ahora se configuran varias carpetas (una por renglón
en ``correo_config.carpeta``) y cada una guarda hasta dónde se leyó en ``bancos.correo_carpeta``.
Cada correo de la bandeja anota de qué carpeta vino.

Revision ID: 0048_correo_carpetas
Revises: 0047_modelo_sugerido
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048_correo_carpetas"
down_revision: str | None = "0047_modelo_sugerido"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

B = "bancos"
ROL_APP = "municipal_app"


def upgrade() -> None:
    op.alter_column("correo_config", "carpeta", type_=sa.Text, schema=B)
    op.create_table(
        "correo_carpeta",
        sa.Column("nombre", sa.String(100), primary_key=True),
        sa.Column("uidvalidity", sa.BigInteger, nullable=True),
        sa.Column("ultimo_uid", sa.BigInteger, nullable=True),
        schema=B,
    )
    # Lo leído hasta ahora (una sola carpeta) pasa a la tabla nueva.
    op.execute(
        f"INSERT INTO {B}.correo_carpeta (nombre, uidvalidity, ultimo_uid) "
        f"SELECT carpeta, uidvalidity, ultimo_uid FROM {B}.correo_config "
        "WHERE id = 1 AND carpeta <> '' AND uidvalidity IS NOT NULL"
    )
    op.add_column(
        "correo_mensaje",
        sa.Column("carpeta", sa.String(100), nullable=False, server_default=""),
        schema=B,
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {B}.correo_carpeta TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.drop_column("correo_mensaje", "carpeta", schema=B)
    op.drop_table("correo_carpeta", schema=B)
    # Si había varias carpetas, queda la primera.
    op.execute(f"UPDATE {B}.correo_config SET carpeta = left(split_part(carpeta, E'\\n', 1), 100)")
    op.alter_column("correo_config", "carpeta", type_=sa.String(100), schema=B)
