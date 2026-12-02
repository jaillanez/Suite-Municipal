"""Contabilidad: sectores, objetos del gasto, partidas presupuestarias y plan de cuentas.

Carga los datos reales que ya usa el municipio en suite-tarjeta (presupuesto y ejecución oficiales
2025/2026): 9 sectores, 6 objetos del gasto y 151 partidas de gastos. El plan de cuentas contable
queda vacío: no existe en suite-tarjeta y lo define el municipio.

Revision ID: 0005_contabilidad
Revises: 0004_proveedores_inscripcion
Create Date: 2026-12-02
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_contabilidad"
down_revision: str | None = "0004_proveedores_inscripcion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
ESQUEMA = "contabilidad"
TS = sa.DateTime(timezone=True)
CARGA = "Carga inicial desde suite-tarjeta"
ORIGEN_GASTOS = "Presupuesto y ejecución oficiales 2025/2026 (suite-tarjeta)"
DATOS = Path(__file__).parent.parent / "data" / "partidas_gasto_2025_2026.csv"

# Fuente: suite-tarjeta, migración 8ca1b2d3e4f5_contable_fase_0.
SECTORES = [
    ("INT", "Intendencia"),
    ("GOB", "Gobierno"),
    ("HAC", "Hacienda"),
    ("OBR", "Obras"),
    ("SER", "Servicios"),
    ("AS", "Acción Social"),
    ("CD", "Concejo Deliberante"),
    ("JFM", "Juzgado de Faltas Municipal"),
    ("AGM", "Asesoría General Municipal"),
]
# Fuente: suite-tarjeta, portal_contable._OBJETOS_GASTO.
OBJETOS = [
    ("20101", "Personal"),
    ("20102", "Bienes y Servicios"),
    ("20103", "Transferencias"),
    ("20104", "Mantenimiento"),
    ("20201", "Trabajos Públicos"),
    ("20202", "Bienes de Capital"),
]


def _auditoria() -> tuple[datetime, str]:
    return datetime.now(UTC), CARGA


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {ESQUEMA}")
    op.create_table(
        "sector",
        sa.Column("codigo", sa.String(10), nullable=False),
        sa.Column("nombre", sa.String(160), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("codigo", name=op.f("pk_sector")),
        schema=ESQUEMA,
    )
    op.create_index(
        "uq_sector_nombre", "sector", [sa.text("lower(nombre)")], unique=True, schema=ESQUEMA
    )
    op.create_table(
        "objeto_gasto",
        sa.Column("prefijo", sa.String(5), nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("prefijo", name=op.f("pk_objeto_gasto")),
        sa.CheckConstraint("prefijo ~ '^2[0-9]{4}$'", name=op.f("ck_objeto_gasto_prefijo")),
        schema=ESQUEMA,
    )
    op.create_table(
        "partida",
        sa.Column("codigo", sa.String(11), nullable=False),
        sa.Column("descripcion", sa.String(200), nullable=False),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("objeto_prefijo", sa.String(5), nullable=True),
        sa.Column("asignacion", sa.String(12), nullable=True),
        sa.Column("sector_codigo", sa.String(10), nullable=True),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("origen", sa.String(200), nullable=False, server_default=""),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("codigo", name=op.f("pk_partida")),
        sa.ForeignKeyConstraint(
            ["objeto_prefijo"],
            [f"{ESQUEMA}.objeto_gasto.prefijo"],
            name=op.f("fk_partida_objeto_prefijo_objeto_gasto"),
        ),
        sa.ForeignKeyConstraint(
            ["sector_codigo"],
            [f"{ESQUEMA}.sector.codigo"],
            name=op.f("fk_partida_sector_codigo_sector"),
        ),
        sa.CheckConstraint("codigo ~ '^[12][0-9]{10}$'", name=op.f("ck_partida_codigo")),
        # Recursos: sin objeto ni asignación. Gastos: objeto = primeros 5 dígitos y asignación.
        sa.CheckConstraint(
            "(tipo = 'recurso' AND left(codigo, 1) = '1' AND objeto_prefijo IS NULL "
            "AND asignacion IS NULL AND sector_codigo IS NULL) OR "
            "(tipo = 'gasto' AND left(codigo, 1) = '2' AND objeto_prefijo = left(codigo, 5) "
            "AND asignacion IN ('directa', 'compartida'))",
            name=op.f("ck_partida_tipo"),
        ),
        sa.CheckConstraint(
            "asignacion IS DISTINCT FROM 'compartida' OR sector_codigo IS NULL",
            name=op.f("ck_partida_compartida_sin_sector"),
        ),
        schema=ESQUEMA,
    )
    op.create_index("ix_partida_sector", "partida", ["sector_codigo"], schema=ESQUEMA)
    op.create_index("ix_partida_objeto", "partida", ["objeto_prefijo"], schema=ESQUEMA)
    op.create_table(
        "cuenta",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("codigo", sa.String(30), nullable=False),
        sa.Column("nombre", sa.String(200), nullable=False),
        sa.Column("padre_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("imputable", sa.Boolean(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cuenta")),
        sa.UniqueConstraint("codigo", name=op.f("uq_cuenta_codigo")),
        sa.ForeignKeyConstraint(
            ["padre_id"], [f"{ESQUEMA}.cuenta.id"], name=op.f("fk_cuenta_padre_id_cuenta")
        ),
        sa.CheckConstraint("padre_id IS DISTINCT FROM id", name=op.f("ck_cuenta_padre")),
        schema=ESQUEMA,
    )
    op.create_index("ix_cuenta_padre", "cuenta", ["padre_id"], schema=ESQUEMA)

    # --- Datos reales ---
    ahora, por = _auditoria()
    sector = sa.table(
        "sector",
        sa.column("codigo"),
        sa.column("nombre"),
        sa.column("activo"),
        sa.column("actualizado_en"),
        sa.column("actualizado_por"),
        schema=ESQUEMA,
    )
    op.bulk_insert(
        sector,
        [
            {
                "codigo": c,
                "nombre": n,
                "activo": True,
                "actualizado_en": ahora,
                "actualizado_por": por,
            }
            for c, n in SECTORES
        ],
    )
    objeto = sa.table(
        "objeto_gasto",
        sa.column("prefijo"),
        sa.column("nombre"),
        sa.column("activo"),
        sa.column("actualizado_en"),
        sa.column("actualizado_por"),
        schema=ESQUEMA,
    )
    op.bulk_insert(
        objeto,
        [
            {
                "prefijo": p,
                "nombre": n,
                "activo": True,
                "actualizado_en": ahora,
                "actualizado_por": por,
            }
            for p, n in OBJETOS
        ],
    )
    partida = sa.table(
        "partida",
        sa.column("codigo"),
        sa.column("descripcion"),
        sa.column("tipo"),
        sa.column("objeto_prefijo"),
        sa.column("asignacion"),
        sa.column("sector_codigo"),
        sa.column("activo"),
        sa.column("origen"),
        sa.column("actualizado_en"),
        sa.column("actualizado_por"),
        schema=ESQUEMA,
    )
    with DATOS.open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    op.bulk_insert(
        partida,
        [
            {
                "codigo": f["codigo"],
                "descripcion": " ".join(f["descripcion"].split()),
                "tipo": "gasto",
                "objeto_prefijo": f["codigo"][:5],
                "asignacion": f["asignacion"],
                "sector_codigo": f["sector"] or None,
                "activo": True,
                "origen": ORIGEN_GASTOS,
                "actualizado_en": ahora,
                "actualizado_por": por,
            }
            for f in filas
        ],
    )

    # La app lee, crea y modifica; no borra (se desactiva).
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {ESQUEMA} TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.sector TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.objeto_gasto TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.partida TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.cuenta TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TABLE {ESQUEMA}.cuenta")
    op.execute(f"DROP TABLE {ESQUEMA}.partida")
    op.execute(f"DROP TABLE {ESQUEMA}.objeto_gasto")
    op.execute(f"DROP TABLE {ESQUEMA}.sector")
    op.execute(f"DROP SCHEMA {ESQUEMA}")
