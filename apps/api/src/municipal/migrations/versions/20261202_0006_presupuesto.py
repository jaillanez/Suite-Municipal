"""Presupuesto: preparación del anteproyecto (ejercicios, necesidades, proyección y cierre).

Carga datos reales de suite-tarjeta:
- Ejecución 2025 y 2026 de las 151 partidas de gastos (crédito inicial y vigente, devengado y
  pagado), del archivo ``contable_ejecucion_2025_2026.csv`` (rama ``produccion``).
- Sectores habilitados en las partidas compartidas: los seis sectores del Departamento Ejecutivo
  (INT, GOB, HAC, OBR, SER, AS), como en la migración ``e2a7b8c9d0f1`` de suite-tarjeta.
- Catálogos de los formularios de necesidades (tipos, rubros por tipo, unidades y frecuencias con
  su cantidad de veces por año), de las migraciones ``bfd4e5f6a7c8``, ``k8a3b4c5d6e7`` y
  ``m0c5d6e7f8a9`` de suite-tarjeta. Se administran desde la aplicación.

No crea ningún ejercicio: lo abre Hacienda desde la aplicación.

Revision ID: 0006_presupuesto
Revises: 0005_contabilidad
Create Date: 2026-12-02
"""

from __future__ import annotations

import csv
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_presupuesto"
down_revision: str | None = "0005_contabilidad"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
ESQUEMA = "presupuesto"
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
CARGA = "Carga inicial desde suite-tarjeta"
ORIGEN = "Presupuesto y ejecución oficiales 2025/2026 (suite-tarjeta)"
DATOS = Path(__file__).parent.parent / "data" / "ejecucion_gastos_2025_2026.csv"

SECTORES_EJECUTIVO = ("INT", "GOB", "HAC", "OBR", "SER", "AS")

TIPOS = (
    "Bien de consumo",
    "Bien de uso",
    "Servicio",
    "Obra pública",
    "Programa/Actividad",
    "Otro",
)
RUBROS = (
    ("Librería y oficina", "Bien de consumo"),
    ("Limpieza e higiene", "Bien de consumo"),
    ("Alimentos", "Bien de consumo"),
    ("Combustibles", "Bien de consumo"),
    ("Otros bienes de consumo", "Bien de consumo"),
    ("Equipamiento informático", "Bien de uso"),
    ("Mobiliario", "Bien de uso"),
    ("Herramientas y maquinaria", "Bien de uso"),
    ("Vehículos y movilidad", "Bien de uso"),
    ("Otros bienes de uso", "Bien de uso"),
    ("Servicios profesionales", "Servicio"),
    ("Mantenimiento y reparaciones", "Servicio"),
    ("Alquileres", "Servicio"),
    ("Otros servicios", "Servicio"),
    ("Obras públicas", "Obra pública"),
    ("Transferencias", "Programa/Actividad"),
    ("Programas y proyectos", "Programa/Actividad"),
    ("Personal", "Otro"),
    ("Activos financieros", "Otro"),
    ("Otros", "Otro"),
)
UNIDADES = ("Unidad", "Litro", "Kilogramo", "Metro", "Mes", "Servicio", "Lote")
FRECUENCIAS = (
    ("Única", 1),
    ("Anual", 1),
    ("Semestral", 2),
    ("Trimestral", 4),
    ("Bimestral", 6),
    ("Mensual", 12),
)


def _auditoria_cols() -> list[sa.Column[Any]]:
    return [
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
    ]


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {ESQUEMA}")

    op.create_table(
        "ejecucion_historica",
        sa.Column("partida_codigo", sa.String(11), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("credito_inicial", IMPORTE, nullable=False),
        sa.Column("credito_vigente", IMPORTE, nullable=False),
        sa.Column("devengado", IMPORTE, nullable=False),
        sa.Column("pagado", IMPORTE, nullable=False),
        sa.Column("origen", sa.String(200), nullable=False),
        sa.PrimaryKeyConstraint("partida_codigo", "anio", name=op.f("pk_ejecucion_historica")),
        sa.ForeignKeyConstraint(
            ["partida_codigo"],
            ["contabilidad.partida.codigo"],
            name=op.f("fk_ejecucion_historica_partida_codigo_partida"),
        ),
        schema=ESQUEMA,
    )

    op.create_table(
        "partida_sector",
        sa.Column("partida_codigo", sa.String(11), nullable=False),
        sa.Column("sector_codigo", sa.String(10), nullable=False),
        sa.PrimaryKeyConstraint("partida_codigo", "sector_codigo", name=op.f("pk_partida_sector")),
        sa.ForeignKeyConstraint(
            ["partida_codigo"],
            ["contabilidad.partida.codigo"],
            name=op.f("fk_partida_sector_partida_codigo_partida"),
        ),
        sa.ForeignKeyConstraint(
            ["sector_codigo"],
            ["contabilidad.sector.codigo"],
            name=op.f("fk_partida_sector_sector_codigo_sector"),
        ),
        schema=ESQUEMA,
    )

    op.create_table(
        "responsable",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("nombre", sa.String(160), nullable=False),
        sa.Column("sector_codigo", sa.String(10), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        *_auditoria_cols(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_responsable")),
        sa.ForeignKeyConstraint(
            ["sector_codigo"],
            ["contabilidad.sector.codigo"],
            name=op.f("fk_responsable_sector_codigo_sector"),
        ),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_responsable_email")),
        schema=ESQUEMA,
    )
    # Una persona responde por un solo sector a la vez.
    op.create_index(
        "uq_responsable_email_activo",
        "responsable",
        ["email"],
        unique=True,
        schema=ESQUEMA,
        postgresql_where=sa.text("activo"),
    )

    op.create_table(
        "catalogo",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("categoria", sa.String(12), nullable=False),
        sa.Column("valor", sa.String(120), nullable=False),
        sa.Column("tipo_padre", sa.String(120), nullable=True),
        sa.Column("multiplicador", sa.Numeric(8, 2), nullable=True),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        *_auditoria_cols(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalogo")),
        sa.CheckConstraint(
            "categoria IN ('tipo', 'rubro', 'unidad', 'frecuencia')",
            name=op.f("ck_catalogo_categoria"),
        ),
        sa.CheckConstraint(
            "(categoria = 'frecuencia') = (multiplicador IS NOT NULL) "
            "AND (multiplicador IS NULL OR multiplicador > 0)",
            name=op.f("ck_catalogo_multiplicador"),
        ),
        sa.CheckConstraint(
            "(categoria = 'rubro') = (tipo_padre IS NOT NULL)", name=op.f("ck_catalogo_tipo_padre")
        ),
        schema=ESQUEMA,
    )
    op.create_index(
        "uq_catalogo_valor",
        "catalogo",
        ["categoria", sa.text("lower(valor)")],
        unique=True,
        schema=ESQUEMA,
    )

    op.create_table(
        "ejercicio",
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("pauta_porcentaje", sa.Numeric(7, 2), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *_auditoria_cols(),
        sa.PrimaryKeyConstraint("anio", name=op.f("pk_ejercicio")),
        sa.CheckConstraint("anio BETWEEN 2025 AND 2100", name=op.f("ck_ejercicio_anio")),
        sa.CheckConstraint(
            "estado IN ('preparacion', 'cerrado')", name=op.f("ck_ejercicio_estado")
        ),
        sa.CheckConstraint(
            "pauta_porcentaje >= 0 AND pauta_porcentaje <= 1000", name=op.f("ck_ejercicio_pauta")
        ),
        sa.CheckConstraint("version >= 0", name=op.f("ck_ejercicio_version")),
        schema=ESQUEMA,
    )

    op.create_table(
        "necesidad",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("sector_codigo", sa.String(10), nullable=False),
        sa.Column("dependencia", sa.String(240), nullable=False),
        sa.Column("programa", sa.String(240), nullable=False),
        sa.Column("tipo", sa.String(120), nullable=False),
        sa.Column("rubro", sa.String(120), nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=False),
        sa.Column("fundamentacion", sa.Text(), nullable=False),
        sa.Column("unidad", sa.String(120), nullable=False),
        sa.Column("cantidad", sa.Numeric(14, 2), nullable=False),
        sa.Column("frecuencia", sa.String(120), nullable=False),
        sa.Column("multiplicador", sa.Numeric(8, 2), nullable=False),
        sa.Column("cantidad_anual", sa.Numeric(16, 2), nullable=False),
        sa.Column("prioridad", sa.String(5), nullable=False),
        sa.Column("costo_unitario", IMPORTE, nullable=False),
        sa.Column("costo_total", IMPORTE, nullable=False),
        sa.Column("costo_total_manual", sa.Boolean(), nullable=False),
        sa.Column("motivo_costo_manual", sa.Text(), nullable=False),
        sa.Column("fuente_costo", sa.String(240), nullable=False),
        sa.Column("ubicacion", sa.String(240), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("partida_codigo", sa.String(11), nullable=True),
        sa.Column("estado", sa.String(10), nullable=False),
        sa.Column("observacion_hacienda", sa.Text(), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        *_auditoria_cols(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_necesidad")),
        sa.ForeignKeyConstraint(
            ["anio"], [f"{ESQUEMA}.ejercicio.anio"], name=op.f("fk_necesidad_anio_ejercicio")
        ),
        sa.ForeignKeyConstraint(
            ["sector_codigo"],
            ["contabilidad.sector.codigo"],
            name=op.f("fk_necesidad_sector_codigo_sector"),
        ),
        sa.ForeignKeyConstraint(
            ["partida_codigo"],
            ["contabilidad.partida.codigo"],
            name=op.f("fk_necesidad_partida_codigo_partida"),
        ),
        sa.CheckConstraint(
            "estado IN ('borrador', 'enviada', 'aprobada', 'devuelta', 'anulada')",
            name=op.f("ck_necesidad_estado"),
        ),
        sa.CheckConstraint(
            "prioridad IN ('alta', 'media', 'baja')", name=op.f("ck_necesidad_prioridad")
        ),
        sa.CheckConstraint(
            "cantidad >= 0 AND costo_unitario >= 0 AND costo_total >= 0 AND multiplicador > 0",
            name=op.f("ck_necesidad_importes"),
        ),
        # Una necesidad aprobada siempre tiene partida.
        sa.CheckConstraint(
            "estado <> 'aprobada' OR partida_codigo IS NOT NULL",
            name=op.f("ck_necesidad_aprobada_con_partida"),
        ),
        schema=ESQUEMA,
    )
    op.create_index(
        "ix_necesidad_anio_sector", "necesidad", ["anio", "sector_codigo", "estado"], schema=ESQUEMA
    )

    op.create_table(
        "proyeccion_sector",
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("sector_codigo", sa.String(10), nullable=False),
        sa.Column("estado", sa.String(10), nullable=False),
        sa.Column("observacion_hacienda", sa.Text(), nullable=False),
        *_auditoria_cols(),
        sa.PrimaryKeyConstraint("anio", "sector_codigo", name=op.f("pk_proyeccion_sector")),
        sa.ForeignKeyConstraint(
            ["anio"],
            [f"{ESQUEMA}.ejercicio.anio"],
            name=op.f("fk_proyeccion_sector_anio_ejercicio"),
        ),
        sa.ForeignKeyConstraint(
            ["sector_codigo"],
            ["contabilidad.sector.codigo"],
            name=op.f("fk_proyeccion_sector_sector_codigo_sector"),
        ),
        sa.CheckConstraint(
            "estado IN ('borrador', 'enviada', 'aprobada', 'devuelta')",
            name=op.f("ck_proyeccion_sector_estado"),
        ),
        schema=ESQUEMA,
    )

    op.create_table(
        "proyeccion_linea",
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("sector_codigo", sa.String(10), nullable=False),
        sa.Column("partida_codigo", sa.String(11), nullable=False),
        sa.Column("metodo", sa.String(10), nullable=False),
        sa.Column("monto_base", IMPORTE, nullable=False),
        sa.Column("justificacion", sa.Text(), nullable=False),
        *_auditoria_cols(),
        sa.PrimaryKeyConstraint(
            "anio", "sector_codigo", "partida_codigo", name=op.f("pk_proyeccion_linea")
        ),
        sa.ForeignKeyConstraint(
            ["anio", "sector_codigo"],
            [f"{ESQUEMA}.proyeccion_sector.anio", f"{ESQUEMA}.proyeccion_sector.sector_codigo"],
            name=op.f("fk_proyeccion_linea_sector"),
        ),
        sa.ForeignKeyConstraint(
            ["partida_codigo"],
            ["contabilidad.partida.codigo"],
            name=op.f("fk_proyeccion_linea_partida_codigo_partida"),
        ),
        sa.CheckConstraint(
            "metodo IN ('historico', 'propio')", name=op.f("ck_proyeccion_linea_metodo")
        ),
        sa.CheckConstraint("monto_base >= 0", name=op.f("ck_proyeccion_linea_monto")),
        sa.CheckConstraint(
            "metodo <> 'propio' OR length(trim(justificacion)) >= 3",
            name=op.f("ck_proyeccion_linea_justificacion"),
        ),
        schema=ESQUEMA,
    )

    # Versiones cerradas del anteproyecto: solo se agregan.
    op.create_table(
        "cierre",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("accion", sa.String(8), nullable=False),
        sa.Column("total", IMPORTE, nullable=False),
        sa.Column("consolidado", postgresql.JSONB(), nullable=False),
        sa.Column("ocurrido_en", TS, nullable=False),
        sa.Column("actor_id", sa.String(120), nullable=False),
        sa.Column("actor_nombre", sa.String(160), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cierre")),
        sa.ForeignKeyConstraint(
            ["anio"], [f"{ESQUEMA}.ejercicio.anio"], name=op.f("fk_cierre_anio_ejercicio")
        ),
        sa.CheckConstraint("accion IN ('cerrar', 'reabrir')", name=op.f("ck_cierre_accion")),
        schema=ESQUEMA,
    )
    op.create_index("ix_cierre_anio", "cierre", ["anio", "ocurrido_en"], schema=ESQUEMA)

    # --- Datos reales ---
    ahora = datetime.now(UTC)
    with DATOS.open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    historica = sa.table(
        "ejecucion_historica",
        sa.column("partida_codigo"),
        sa.column("anio"),
        sa.column("credito_inicial"),
        sa.column("credito_vigente"),
        sa.column("devengado"),
        sa.column("pagado"),
        sa.column("origen"),
        schema=ESQUEMA,
    )
    op.bulk_insert(
        historica,
        [
            {
                "partida_codigo": f["codigo"],
                "anio": anio,
                "credito_inicial": f[f"credito_inicial_{anio}"],
                "credito_vigente": f[f"credito_vigente_{anio}"],
                "devengado": f[f"devengado_{anio}"],
                "pagado": f[f"pagado_{anio}"],
                "origen": ORIGEN,
            }
            for f in filas
            for anio in (2025, 2026)
        ],
    )
    partida_sector = sa.table(
        "partida_sector", sa.column("partida_codigo"), sa.column("sector_codigo"), schema=ESQUEMA
    )
    op.bulk_insert(
        partida_sector,
        [
            {"partida_codigo": f["codigo"], "sector_codigo": s}
            for f in filas
            if f["tipo"] == "COMPARTIDA"
            for s in SECTORES_EJECUTIVO
        ],
    )
    catalogo = sa.table(
        "catalogo",
        sa.column("id"),
        sa.column("categoria"),
        sa.column("valor"),
        sa.column("tipo_padre"),
        sa.column("multiplicador"),
        sa.column("orden"),
        sa.column("activo"),
        sa.column("actualizado_en"),
        sa.column("actualizado_por"),
        schema=ESQUEMA,
    )
    items: list[tuple[str, str, str | None, int | None]] = [
        *(("tipo", v, None, None) for v in TIPOS),
        *(("rubro", v, padre, None) for v, padre in RUBROS),
        *(("unidad", v, None, None) for v in UNIDADES),
        *(("frecuencia", v, None, m) for v, m in FRECUENCIAS),
    ]
    op.bulk_insert(
        catalogo,
        [
            {
                "id": uuid.uuid5(uuid.NAMESPACE_URL, f"suite-municipal/presupuesto/{cat}/{valor}"),
                "categoria": cat,
                "valor": valor,
                "tipo_padre": padre,
                "multiplicador": mult,
                "orden": (orden + 1) * 10,
                "activo": True,
                "actualizado_en": ahora,
                "actualizado_por": CARGA,
            }
            for orden, (cat, valor, padre, mult) in enumerate(items)
        ],
    )

    # Permisos de la app: no borra (salvo los sectores de una partida compartida, que se
    # reemplazan), y el historial de cierres solo se agrega.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {ESQUEMA} TO {ROL_APP};
                REVOKE ALL ON ALL TABLES IN SCHEMA {ESQUEMA} FROM {ROL_APP};
                GRANT SELECT ON {ESQUEMA}.ejecucion_historica TO {ROL_APP};
                GRANT SELECT, INSERT, DELETE ON {ESQUEMA}.partida_sector TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.responsable TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.catalogo TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.ejercicio TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.necesidad TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.proyeccion_sector TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {ESQUEMA}.proyeccion_linea TO {ROL_APP};
                GRANT SELECT, INSERT ON {ESQUEMA}.cierre TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    for tabla in (
        "cierre",
        "proyeccion_linea",
        "proyeccion_sector",
        "necesidad",
        "ejercicio",
        "catalogo",
        "responsable",
        "partida_sector",
        "ejecucion_historica",
    ):
        op.execute(f"DROP TABLE {ESQUEMA}.{tabla}")
    op.execute(f"DROP SCHEMA {ESQUEMA}")
