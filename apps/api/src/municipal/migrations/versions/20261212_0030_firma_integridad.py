"""Firma electrónica con clave de firma y huella de integridad de las actuaciones (12/12/2026).

- ``actuacion.huella``: SHA-256 encadenado (ver ``expedientes.domain.integridad``). Las actuaciones
  que ya existían reciben su huella acá: prueban integridad desde hoy en adelante.
- ``actuacion.firmada``: la persona la confirmó con su clave de firma.
- ``adjunto.sha256``: huella de cada archivo.
- ``expediente.ultima_huella``: para encadenar la próxima actuación.
- ``clave_firma``: una por persona (cifrada con scrypt), con intentos fallidos y bloqueo.
- ``configuracion``: si la firma es obligatoria (arranca en NO, para que cada persona cree antes su
  clave).

La aplicación sigue sin poder modificar ni borrar actuaciones ni adjuntos (solo SELECT e INSERT).

Revision ID: 0030_firma_integridad
Revises: 0029_flujos_expediente
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

from municipal.modules.expedientes.domain.integridad import (
    DatosActuacion,
    huella_actuacion,
    huella_archivo,
)

revision: str = "0030_firma_integridad"
down_revision: str | None = "0029_flujos_expediente"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)


def _rellenar() -> None:
    con = op.get_bind()
    for id_adj, contenido in con.execute(sa.text(f"SELECT id, contenido FROM {E}.adjunto")):
        con.execute(
            sa.text(f"UPDATE {E}.adjunto SET sha256 = :h WHERE id = :id"),
            {"h": huella_archivo(bytes(contenido)), "id": id_adj},
        )
    adjuntos: dict[object, list[str]] = {}
    for id_act, h in con.execute(
        sa.text(f"SELECT actuacion_id, sha256 FROM {E}.adjunto ORDER BY id")
    ):
        adjuntos.setdefault(id_act, []).append(h)
    ultima: dict[object, str] = {}
    filas = con.execute(
        sa.text(
            f"SELECT id, expediente_id, orden, tipo, oficina_codigo, texto, fojas, folio_desde, "
            f"folio_hasta, autor_id, autor_nombre, creada_en FROM {E}.actuacion "
            "ORDER BY expediente_id, orden"
        )
    ).all()
    for f in filas:
        h = huella_actuacion(
            ultima.get(f.expediente_id),
            DatosActuacion(
                str(f.expediente_id),
                f.orden,
                f.tipo,
                f.oficina_codigo,
                f.texto,
                f.fojas,
                f.folio_desde,
                f.folio_hasta,
                f.autor_id,
                f.autor_nombre,
                f.creada_en,
                tuple(adjuntos.get(f.id, [])),
                False,
            ),
        )
        ultima[f.expediente_id] = h
        con.execute(
            sa.text(f"UPDATE {E}.actuacion SET huella = :h WHERE id = :id"), {"h": h, "id": f.id}
        )
    for id_exp, h in ultima.items():
        con.execute(
            sa.text(f"UPDATE {E}.expediente SET ultima_huella = :h WHERE id = :id"),
            {"h": h, "id": id_exp},
        )


def upgrade() -> None:
    op.add_column("actuacion", sa.Column("huella", sa.String(64)), schema=E)
    op.add_column(
        "actuacion",
        sa.Column("firmada", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=E,
    )
    op.add_column("adjunto", sa.Column("sha256", sa.String(64)), schema=E)
    op.add_column("expediente", sa.Column("ultima_huella", sa.String(64)), schema=E)
    op.create_table(
        "clave_firma",
        sa.Column("actor_id", sa.String(80), nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("clave", sa.String(300), nullable=False),
        sa.Column("intentos_fallidos", sa.Integer(), nullable=False),
        sa.Column("bloqueada_hasta", TS),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("actor_id", name=op.f("pk_clave_firma")),
        schema=E,
    )
    tabla = op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("firma_obligatoria", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuracion")),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_unica")),
        schema=E,
    )
    op.bulk_insert(
        tabla,
        [
            {
                "id": 1,
                "firma_obligatoria": False,
                "actualizado_en": datetime.now(UTC),
                "actualizado_por": "migración",
            }
        ],
    )
    _rellenar()
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {E}.clave_firma TO {ROL_APP};
                GRANT SELECT, UPDATE ON {E}.configuracion TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.drop_table("configuracion", schema=E)
    op.drop_table("clave_firma", schema=E)
    op.drop_column("expediente", "ultima_huella", schema=E)
    op.drop_column("adjunto", "sha256", schema=E)
    op.drop_column("actuacion", "firmada", schema=E)
    op.drop_column("actuacion", "huella", schema=E)
