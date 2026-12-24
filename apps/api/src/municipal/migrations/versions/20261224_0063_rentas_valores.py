"""Rentas: valores de la Ordenanza Tributaria Anual, con vigencia.

- ``norma``: la OTA de cada año o un decreto que actualiza valores, con la fecha desde la que rige.
- ``concepto``: qué se fija (categoría B de inmuebles, UTM, certificado…) y qué cantidades lleva.
- ``valor``: cuánto vale cada concepto en cada norma y en qué artículo está.
- ``configuracion``: oficina de Rentas, oficinas de consulta y los dos criterios de cálculo que la
  ordenanza deja abiertos (se pueden cambiar cuando Rentas los confirme).

Siembra la OTA 2027 desde ``data/rentas_ota_2027.csv``, sacada del texto que entregó el municipio.
Queda **sin confirmar**: ese texto no trae número de ordenanza ni fecha de sanción.

Revision ID: 0063_rentas_valores
Revises: 0062_concepto_importe_boleta
Create Date: 2026-12-24
"""

from __future__ import annotations

import csv
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0063_rentas_valores"
down_revision: str | None = "0062_concepto_importe_boleta"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "rentas"
ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
CSV = Path(__file__).resolve().parent.parent / "data" / "rentas_ota_2027.csv"


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {E}")
    op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("oficina_rentas", sa.String(12), nullable=False),
        sa.Column("oficinas_consulta", postgresql.ARRAY(sa.String(12)), nullable=False),
        sa.Column("redondeo", sa.String(10), nullable=False),
        sa.Column("orden_baldio", sa.String(15), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuracion")),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_unica")),
        sa.CheckConstraint(
            "redondeo IN ('al_final', 'antes')", name=op.f("ck_configuracion_redondeo")
        ),
        sa.CheckConstraint(
            "orden_baldio IN ('tope_primero', 'mitad_primero')",
            name=op.f("ck_configuracion_orden_baldio"),
        ),
        schema=E,
    )
    norma = op.create_table(
        "norma",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("numero", sa.String(40), nullable=False),
        sa.Column("fecha_sancion", sa.Date(), nullable=True),
        sa.Column("vigente_desde", sa.Date(), nullable=False),
        sa.Column("confirmada", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_norma")),
        sa.UniqueConstraint("vigente_desde", name=op.f("uq_norma_vigente_desde")),
        sa.CheckConstraint("NOT confirmada OR numero <> ''", name=op.f("ck_norma_confirmada")),
        schema=E,
    )
    concepto = op.create_table(
        "concepto",
        sa.Column("codigo", sa.String(60), nullable=False),
        sa.Column("grupo", sa.String(20), nullable=False),
        sa.Column("nombre", sa.String(250), nullable=False),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("multiplicadores", sa.String(200), nullable=False),
        sa.Column("nota", sa.Text(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("codigo", name=op.f("pk_concepto")),
        sa.CheckConstraint(
            "tipo IN ('utm', 'porcentaje', 'pesos', 'cantidad')", name=op.f("ck_concepto_tipo")
        ),
        schema=E,
    )
    valor = op.create_table(
        "valor",
        sa.Column("norma_id", UUID, nullable=False),
        sa.Column("concepto_codigo", sa.String(60), nullable=False),
        sa.Column("valor", sa.Numeric(18, 2), nullable=False),
        sa.Column("articulo", sa.String(20), nullable=False),
        sa.PrimaryKeyConstraint("norma_id", "concepto_codigo", name=op.f("pk_valor")),
        sa.ForeignKeyConstraint(
            ["norma_id"],
            [f"{E}.norma.id"],
            name=op.f("fk_valor_norma_id_norma"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["concepto_codigo"],
            [f"{E}.concepto.codigo"],
            name=op.f("fk_valor_concepto_codigo_concepto"),
        ),
        sa.CheckConstraint("valor >= 0", name=op.f("ck_valor_valor")),
        schema=E,
    )

    ahora = datetime.now(UTC)
    op.execute(
        f"INSERT INTO {E}.configuracion VALUES "
        "(1, '', '{}', 'al_final', 'tope_primero', now(), 'instalación')"
    )
    with CSV.open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo, delimiter=";"))
    norma_id = uuid.uuid4()
    op.bulk_insert(
        norma,
        [
            {
                "id": norma_id,
                "nombre": "OTA 2027",
                "numero": "",
                "fecha_sancion": None,
                "vigente_desde": date(2027, 1, 1),
                "confirmada": False,
                "actualizado_en": ahora,
                "actualizado_por": "instalación",
            }
        ],
    )
    op.bulk_insert(
        concepto,
        [
            {k: f[k] for k in ("codigo", "grupo", "nombre", "tipo", "multiplicadores", "nota")}
            | {"orden": i}
            for i, f in enumerate(filas, 1)
        ],
    )
    op.bulk_insert(
        valor,
        [
            {
                "norma_id": norma_id,
                "concepto_codigo": f["codigo"],
                "valor": Decimal(f["valor"]),
                "articulo": f["articulo"],
            }
            for f in filas
        ],
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {E} TO {ROL_APP};
                GRANT SELECT, UPDATE ON {E}.configuracion TO {ROL_APP};
                GRANT SELECT ON {E}.concepto TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {E}.norma, {E}.valor TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tabla in ("valor", "concepto", "norma", "configuracion"):
        op.drop_table(tabla, schema=E)
    op.execute(f"DROP SCHEMA {E}")
