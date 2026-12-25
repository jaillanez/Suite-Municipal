"""Declaración jurada anual de los comercios (OTA 2027, art. 19 b.2 a b.5).

Esquema propio: ``ejercicio`` (vencimiento y si se puede presentar por internet), ``declaracion``,
``archivo`` e ``historial``. El 2027 queda cargado con el vencimiento de la ordenanza y CERRADO al
público: lo abre Comercio desde su configuración.

Revision ID: 0071_declaraciones
Revises: 0070_codigo_seguimiento
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0071_declaraciones"
down_revision: str | None = "0070_codigo_seguimiento"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
E = "declaraciones"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
PESOS = sa.Numeric(18, 2)


def _texto(nombre: str, largo: int | None = None) -> sa.Column[str]:
    tipo = sa.String(largo) if largo else sa.Text()
    return sa.Column(nombre, tipo, nullable=False, server_default="")


def _bool(nombre: str) -> sa.Column[bool]:
    return sa.Column(nombre, sa.Boolean(), nullable=False, server_default=sa.false())


def _nulo(nombre: str, tipo: Any) -> sa.Column[Any]:
    return sa.Column(nombre, tipo, nullable=True)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {E}")
    op.create_table(
        "ejercicio",
        sa.Column("anio", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("vence_el", sa.Date(), nullable=False),
        _bool("abierta"),
        _bool("iva_obligatoria"),
        sa.Column("sin_iva", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("ultimo_numero", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("actualizado_en", TS, nullable=False, server_default=sa.func.now()),
        _texto("actualizado_por", 120),
        sa.PrimaryKeyConstraint("anio", name=op.f("pk_ejercicio")),
        schema=E,
    )
    op.create_table(
        "declaracion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("ejercicio", sa.Integer(), nullable=False),
        _nulo("numero", sa.Integer()),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("origen", sa.String(6), nullable=False),
        _nulo("rectifica_id", UUID),
        sa.Column("cuit", sa.String(11), nullable=False),
        _texto("nombre", 200),
        _texto("comercio", 200),
        _texto("domicilio", 300),
        _texto("numero_comercio", 20),
        sa.Column("actividad", sa.String(20), nullable=False),
        sa.Column("situacion", sa.String(12), nullable=False),
        sa.Column("importe", PESOS, nullable=False),
        _nulo("ventas", PESOS),
        _nulo("compras", PESOS),
        _nulo("alumnos", sa.Integer()),
        _texto("aclaracion", 1000),
        _texto("firmante", 200),
        _texto("dni", 8),
        _texto("caracter", 15),
        _texto("correo", 255),
        _texto("telefono", 40),
        _texto("cuenta_id", 64),
        _nulo("presentada_el", sa.Date()),
        _bool("fuera_de_termino"),
        _texto("motivo"),
        _texto("arca_resultado", 12),
        _texto("arca_detalle", 1000),
        _texto("arca_por", 120),
        _nulo("arca_en", TS),
        _texto("zona", 1),
        _texto("categoria", 40),
        _nulo("calculo", postgresql.JSONB()),
        _nulo("comercio_id", UUID),
        sa.Column("creada_en", TS, nullable=False),
        sa.Column("actualizada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_declaracion")),
        sa.UniqueConstraint("ejercicio", "numero", name=op.f("uq_declaracion_numero")),
        sa.ForeignKeyConstraint(
            ["ejercicio"], [f"{E}.ejercicio.anio"], name=op.f("fk_declaracion_ejercicio_ejercicio")
        ),
        sa.ForeignKeyConstraint(
            ["rectifica_id"],
            [f"{E}.declaracion.id"],
            name=op.f("fk_declaracion_rectifica_id_declaracion"),
        ),
        sa.ForeignKeyConstraint(
            ["comercio_id"],
            ["rentas.comercio.id"],
            name=op.f("fk_declaracion_comercio_id_comercio"),
        ),
        sa.CheckConstraint(
            "estado IN ('BORRADOR', 'PRESENTADA', 'OBSERVADA', 'ACEPTADA', 'RECHAZADA', "
            "'REEMPLAZADA')",
            name=op.f("ck_declaracion_estado"),
        ),
        # Lo que la oficina ve tiene siempre número y fecha.
        sa.CheckConstraint(
            "estado = 'BORRADOR' OR (numero IS NOT NULL AND presentada_el IS NOT NULL)",
            name=op.f("ck_declaracion_presentada"),
        ),
        sa.CheckConstraint("importe >= 0", name=op.f("ck_declaracion_importe")),
        sa.CheckConstraint("zona IN ('', 'A', 'B')", name=op.f("ck_declaracion_zona")),
        schema=E,
    )
    for columna in ("cuit", "correo", "cuenta_id", "rectifica_id", "comercio_id"):
        op.create_index(op.f(f"ix_declaracion_{columna}"), "declaracion", [columna], schema=E)
    op.create_table(
        "archivo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("declaracion_id", UUID, nullable=False),
        sa.Column("papel", sa.String(12), nullable=False),
        sa.Column("nombre", sa.String(150), nullable=False),
        sa.Column("tipo", sa.String(50), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        sa.Column("vigente", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("subido_en", TS, nullable=False),
        _texto("subido_por", 120),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_archivo")),
        sa.ForeignKeyConstraint(
            ["declaracion_id"],
            [f"{E}.declaracion.id"],
            name=op.f("fk_archivo_declaracion_id_declaracion"),
        ),
        schema=E,
    )
    op.create_table(
        "historial",
        sa.Column("id", UUID, nullable=False),
        sa.Column("declaracion_id", UUID, nullable=False),
        sa.Column("en", TS, nullable=False),
        _texto("por", 120),
        sa.Column("que", sa.String(200), nullable=False),
        _texto("detalle"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_historial")),
        sa.ForeignKeyConstraint(
            ["declaracion_id"],
            [f"{E}.declaracion.id"],
            name=op.f("fk_historial_declaracion_id_declaracion"),
        ),
        schema=E,
    )
    for tabla in ("archivo", "historial"):
        op.create_index(op.f(f"ix_{tabla}_declaracion_id"), tabla, ["declaracion_id"], schema=E)
    op.execute(
        f"INSERT INTO {E}.ejercicio (anio, vence_el, actualizado_por) "
        "VALUES (2027, DATE '2027-01-31', 'OTA 2027, art. 19 b.3')"
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {E} TO {ROL_APP};
                REVOKE ALL ON ALL TABLES IN SCHEMA {E} FROM {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {E}.ejercicio, {E}.declaracion TO {ROL_APP};
                GRANT SELECT, INSERT ON {E}.archivo, {E}.historial TO {ROL_APP};
                GRANT UPDATE (vigente) ON {E}.archivo TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tabla in ("historial", "archivo", "declaracion", "ejercicio"):
        op.drop_table(tabla, schema=E)
    op.execute(f"DROP SCHEMA {E}")
