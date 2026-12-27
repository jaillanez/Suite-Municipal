"""Antenas: registro, habilitación, inspecciones, cuenta y planes (OTA 2027, art. 41 y 43 b).

Esquema propio. Las boletas son liquidaciones de Rentas. La configuración queda sembrada con lo que
respondió el usuario el 2026-12-27; las oficinas las elige un administrador.

Revision ID: 0074_antenas
Revises: 0072_declaraciones
Create Date: 2026-12-27
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0074_antenas"
down_revision: str | None = "0072_declaraciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
E = "antenas"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
PESOS = sa.Numeric(18, 2)
TABLAS = (
    "configuracion",
    "documento",
    "control",
    "numerador",
    "titular",
    "antena",
    "inspeccion",
    "archivo",
    "plan",
    "cuota",
    "cargo",
    "boleta",
    "boleta_cargo",
)
# Los de la OTA 2026 (art. 61) más el seguro. El derecho de construcción, que también figura ahí, se
# controla con su pago.
DOCUMENTOS = (
    "Permiso de la Secretaría de Comunicaciones",
    "Solicitud de inspección",
    "Memoria descriptiva",
    "Cálculo mecánico de la estructura",
    "Planos aprobados por Planeamiento (DPDU)",
    "Seguro",
)
# Lo que el art. 41 de la OTA 2027 manda verificar.
CONTROLES = ("Estabilidad", "Seguridad", "Conservación", "Mantenimiento")


def _c(nombre: str, tipo: Any, **k: Any) -> sa.Column[Any]:
    return sa.Column(nombre, tipo, nullable=False, **k)


def _n(nombre: str, tipo: Any) -> sa.Column[Any]:
    return sa.Column(nombre, tipo, nullable=True)


def _tabla(nombre: str, *cosas: Any, pk: tuple[str, ...] = ("id",)) -> None:
    op.create_table(
        nombre, *cosas, sa.PrimaryKeyConstraint(*pk, name=op.f(f"pk_{nombre}")), schema=E
    )


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    otra = destino.split(".")[1]
    return sa.ForeignKeyConstraint([columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{otra}"))


def _ck(tabla: str, nombre: str, regla: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(regla, name=op.f(f"ck_{tabla}_{nombre}"))


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {E}")
    _tabla(
        "configuracion",
        _c("id", sa.Integer(), autoincrement=False),
        _c("oficina", sa.String(12)),
        _c("oficinas_consulta", postgresql.ARRAY(sa.String(12))),
        _c("empresa", sa.String(120)),
        *(
            _c(f"empresa_{x}", sa.Boolean())
            for x in (
                "carga",
                "carga_existentes",
                "inspecciona",
                "emite",
                "planes",
                "deuda",
                "habilita",
                "anula",
            )
        ),
        _c("vence_mes", sa.Integer()),
        _c("vence_dia", sa.Integer()),
        _c("dias_boleta", sa.Integer()),
        _c("dias_boleta_vencida", sa.Integer()),
        _c("alta_paga_anual", sa.Boolean()),
        _c("altura_corte", sa.Numeric(6, 2)),
        _c("torre_azotea", sa.String(60)),
        _c("azotea_vivienda", sa.String(60)),
        _c("cuotas_maximas", sa.Integer()),
        _c("dias_primera_cuota", sa.Integer()),
        _c("sistema_interes", sa.String(12)),
        _c("plan_solo_vencidas", sa.Boolean()),
        _c("exige_inspeccion", sa.Boolean()),
        _c("dias_subsanar", sa.Integer()),
        _c("actualizado_en", TS),
        _c("actualizado_por", sa.String(120)),
        _ck("configuracion", "unica", "id = 1"),
    )
    _tabla(
        "documento",
        _c("id", UUID),
        _c("nombre", sa.String(200)),
        _c("obligatorio", sa.Boolean()),
        _c("activo", sa.Boolean()),
        _c("orden", sa.Integer()),
    )
    _tabla(
        "control",
        _c("id", UUID),
        _c("texto", sa.String(200)),
        _c("activo", sa.Boolean()),
        _c("orden", sa.Integer()),
    )
    _tabla("numerador", _c("clave", sa.String(20)), _c("ultimo", sa.Integer()), pk=("clave",))
    _tabla(
        "titular",
        _c("id", UUID),
        _c("cuit", sa.String(11)),
        _c("nombre", sa.String(200)),
        _c("domicilio", sa.String(300)),
        _c("correo", sa.String(255)),
        _c("telefono", sa.String(40)),
        _c("contacto", sa.String(200)),
        _c("creado_en", TS),
        _c("actualizado_en", TS),
        _c("actualizado_por", sa.String(120)),
        sa.UniqueConstraint("cuit", name=op.f("uq_titular_cuit")),
    )
    _tabla(
        "antena",
        _c("id", UUID),
        _c("numero", sa.Integer()),
        _c("titular_id", UUID),
        _c("estado", sa.String(12)),
        _c("tipo", sa.String(12)),
        _c("lugar", sa.String(16)),
        _n("altura", sa.Numeric(6, 2)),
        _n("equipos", sa.Integer()),
        _c("domicilio", sa.String(300)),
        _c("nomenclatura", sa.String(15)),
        _n("latitud", sa.Numeric(9, 6)),
        _n("longitud", sa.Numeric(9, 6)),
        _c("codigo_empresa", sa.String(60)),
        _n("presupuesto", PESOS),
        _c("observaciones", sa.String(1000)),
        _c("existente", sa.Boolean()),
        _n("habilitada_el", sa.Date()),
        _n("baja_el", sa.Date()),
        _c("motivo_baja", sa.String(300)),
        _c("creada_en", TS),
        _c("actualizado_en", TS),
        _c("actualizado_por", sa.String(120)),
        sa.UniqueConstraint("numero", name=op.f("uq_antena_numero")),
        _fk("antena", "titular_id", f"{E}.titular.id"),
        _ck("antena", "estado", "estado IN ('en_tramite', 'habilitada', 'baja')"),
        _ck("antena", "habilitada", "estado <> 'habilitada' OR habilitada_el IS NOT NULL"),
        _ck("antena", "equipos", "(tipo = 'micro') = (equipos IS NOT NULL)"),
    )
    _tabla(
        "inspeccion",
        _c("id", UUID),
        _c("antena_id", UUID),
        _c("fecha", sa.Date()),
        _c("inspector", sa.String(120)),
        _c("conforme", sa.Boolean()),
        _n("subsanar_hasta", sa.Date()),
        _c("controles", postgresql.JSONB()),
        _c("observaciones", sa.String(2000)),
        _c("registrada_en", TS),
        _c("registrada_por", sa.String(120)),
        _fk("inspeccion", "antena_id", f"{E}.antena.id"),
        _ck("inspeccion", "subsanar", "conforme = (subsanar_hasta IS NULL)"),
    )
    _tabla(
        "archivo",
        _c("id", UUID),
        _c("antena_id", UUID),
        _n("documento_id", UUID),
        _n("inspeccion_id", UUID),
        _c("nombre", sa.String(160)),
        _c("tipo", sa.String(60)),
        _c("contenido", sa.LargeBinary()),
        _c("vigente", sa.Boolean()),
        _c("subido_en", TS),
        _c("subido_por", sa.String(120)),
        _fk("archivo", "antena_id", f"{E}.antena.id"),
        _fk("archivo", "documento_id", f"{E}.documento.id"),
        _fk("archivo", "inspeccion_id", f"{E}.inspeccion.id"),
        _ck("archivo", "de_que", "(documento_id IS NULL) <> (inspeccion_id IS NULL)"),
    )
    _tabla(
        "plan",
        _c("id", UUID),
        _c("anio", sa.Integer()),
        _c("numero", sa.Integer()),
        _c("titular_id", UUID),
        _c("fecha", sa.Date()),
        _c("modalidad", sa.String(10)),
        _c("capital", PESOS),
        _c("interes_mora", PESOS),
        _c("quita", PESOS),
        _c("tasa", sa.Numeric(6, 2)),
        _c("sistema_interes", sa.String(12)),
        _n("baja_el", sa.Date()),
        _c("motivo_baja", sa.String(300)),
        _c("creado_en", TS),
        _c("creado_por", sa.String(120)),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_plan_anio")),
        _fk("plan", "titular_id", f"{E}.titular.id"),
        _ck("plan", "modalidad", "modalidad IN ('contado', 'normal')"),
        _ck("plan", "importes", "capital > 0 AND interes_mora >= quita AND quita >= 0"),
    )
    _tabla(
        "cuota",
        _c("id", UUID),
        _c("plan_id", UUID),
        _c("numero", sa.Integer()),
        _c("vence_el", sa.Date()),
        _c("capital", PESOS),
        _c("interes", PESOS),
        sa.UniqueConstraint("plan_id", "numero", name=op.f("uq_cuota_plan_id")),
        _fk("cuota", "plan_id", f"{E}.plan.id"),
        _ck("cuota", "importes", "capital > 0 AND interes >= 0"),
    )
    _tabla(
        "cargo",
        _c("id", UUID),
        _c("antena_id", UUID),
        _c("titular_id", UUID),
        _c("tipo", sa.String(12)),
        _c("anio", sa.Integer()),
        _c("concepto_codigo", sa.String(60)),
        _c("detalle", sa.String(250)),
        _c("importe", PESOS),
        _n("vence_el", sa.Date()),
        _c("pasos", postgresql.JSONB()),
        _c("normas", sa.String(300)),
        _n("plan_id", UUID),
        _c("anulado", sa.Boolean()),
        _c("motivo_anulacion", sa.String(300)),
        _c("creado_en", TS),
        _c("creado_por", sa.String(120)),
        _fk("cargo", "antena_id", f"{E}.antena.id"),
        _fk("cargo", "titular_id", f"{E}.titular.id"),
        _fk("cargo", "concepto_codigo", "rentas.concepto.codigo"),
        _fk("cargo", "plan_id", f"{E}.plan.id"),
        _ck("cargo", "importe", "importe > 0"),
        _ck(
            "cargo",
            "tipo",
            "tipo IN ('habilitacion', 'obra', 'anual', 'anterior', 'saldo_plan')",
        ),
    )
    # Lo que se paga una sola vez, o una por año, no se puede cargar dos veces.
    op.create_index(
        "uq_cargo_por_anio",
        "cargo",
        ["antena_id", "tipo", "anio"],
        unique=True,
        schema=E,
        postgresql_where=sa.text("NOT anulado AND tipo IN ('anual', 'anterior')"),
    )
    op.create_index(
        "uq_cargo_unico",
        "cargo",
        ["antena_id", "tipo"],
        unique=True,
        schema=E,
        postgresql_where=sa.text("NOT anulado AND tipo IN ('habilitacion', 'obra')"),
    )
    _tabla(
        "boleta",
        _c("liquidacion_id", UUID),
        _c("titular_id", UUID),
        _n("cuota_id", UUID),
        _fk("boleta", "liquidacion_id", "rentas.liquidacion.id"),
        _fk("boleta", "titular_id", f"{E}.titular.id"),
        _fk("boleta", "cuota_id", f"{E}.cuota.id"),
        pk=("liquidacion_id",),
    )
    _tabla(
        "boleta_cargo",
        _c("liquidacion_id", UUID),
        _c("cargo_id", UUID),
        _fk("boleta_cargo", "liquidacion_id", f"{E}.boleta.liquidacion_id"),
        _fk("boleta_cargo", "cargo_id", f"{E}.cargo.id"),
        pk=("liquidacion_id", "cargo_id"),
    )
    for tabla, columna in (
        ("antena", "titular_id"),
        ("inspeccion", "antena_id"),
        ("archivo", "antena_id"),
        ("plan", "titular_id"),
        ("cargo", "titular_id"),
        ("cargo", "plan_id"),
        ("boleta", "titular_id"),
        ("boleta", "cuota_id"),
        ("boleta_cargo", "cargo_id"),
    ):
        op.create_index(op.f(f"ix_{tabla}_{columna}"), tabla, [columna], schema=E)

    op.execute(
        f"INSERT INTO {E}.configuracion VALUES (1, '', '{{}}', 'Empresa inspectora', "
        # carga, existentes, inspecciona, emite, planes, deuda, habilita, anula
        "true, true, true, true, true, true, false, false, "
        "3, 31, 30, 10, true, 5, 'antena:anual_azotea_mas', '', "
        "24, 30, 'sobre_saldo', true, true, 30, now(), 'migración')"
    )
    for tabla, columna, textos, extra in (
        ("documento", "nombre", DOCUMENTOS, "obligatorio, "),
        ("control", "texto", CONTROLES, ""),
    ):
        for orden, texto in enumerate(textos, start=1):
            op.execute(
                sa.text(
                    f"INSERT INTO {E}.{tabla} (id, {columna}, {extra}activo, orden) "
                    f"VALUES (:id, :t, {'true, ' if extra else ''}true, :o)"
                ).bindparams(id=uuid.uuid4(), t=texto, o=orden)
            )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {E} TO {ROL_APP};
                REVOKE ALL ON ALL TABLES IN SCHEMA {E} FROM {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {E}.configuracion, {E}.documento, {E}.control,
                    {E}.numerador, {E}.titular, {E}.antena TO {ROL_APP};
                -- Lo demás no se corrige: se anula, se da de baja o se reemplaza.
                GRANT SELECT, INSERT ON {E}.inspeccion, {E}.archivo, {E}.plan, {E}.cuota,
                    {E}.cargo, {E}.boleta, {E}.boleta_cargo TO {ROL_APP};
                GRANT UPDATE (vigente) ON {E}.archivo TO {ROL_APP};
                GRANT UPDATE (baja_el, motivo_baja) ON {E}.plan TO {ROL_APP};
                GRANT UPDATE (plan_id, anulado, motivo_anulacion) ON {E}.cargo TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tabla in reversed(TABLAS):
        op.drop_table(tabla, schema=E)
    op.execute(f"DROP SCHEMA {E}")
