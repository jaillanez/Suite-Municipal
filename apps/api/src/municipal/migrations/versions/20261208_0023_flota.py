"""Flota (mantenimiento de vehículos), traída de suite-tarjeta: padrón, legajo, documentos y
vencimientos, lecturas, choferes, fotos, póliza del seguro, configuración y pedidos de
mantenimiento.

Revision ID: 0023_flota
Revises: 0022_retenciones_normativa
Create Date: 2026-12-08
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0023_flota"
down_revision: str | None = "0022_retenciones_normativa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
F = "flota"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
JSONB = postgresql.JSONB()

# Tipos de fábrica (los mismos que suite-tarjeta).
TIPOS_BASE = (
    ("LIVIANO", "Liviano", "LV"),
    ("CAMION", "Camión", "CA"),
    ("MOTO", "Moto", "MO"),
    ("BUS", "Colectivo", "BU"),
    ("MAQUINARIA", "Maquinaria", "MQ"),
    ("ACOPLADO", "Acoplado", "AC"),
    ("OTRO", "Otro", "OT"),
)
DOCUMENTOS = (
    "VTV",
    "SEGURO",
    "CEDULA",
    "PATENTE_PROVINCIAL",
    "PATENTE_MUNICIPAL",
    "HABILITACION",
)


def _pk(tabla: str, *cols: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint(*(cols or ("id",)), name=op.f(f"pk_{tabla}"))


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [f"{F}.{destino}.id"], name=op.f(f"fk_{tabla}_{columna}_{destino}")
    )


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {F}")

    op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("oficina_flota", sa.String(12), nullable=False),
        sa.Column("oficinas_consulta", postgresql.ARRAY(sa.String(12)), nullable=False),
        sa.Column("dias_aviso", JSONB, nullable=False),
        sa.Column("criticos", postgresql.ARRAY(sa.String(30)), nullable=False),
        sa.Column("fuente_seguro", sa.Boolean(), nullable=False),
        sa.Column("telefono_contacto", sa.String(40), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        _pk("configuracion"),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_unica")),
        schema=F,
    )
    op.create_table(
        "catalogo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("clase", sa.String(10), nullable=False),
        sa.Column("codigo", sa.String(20), nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("sigla", sa.String(3), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        _pk("catalogo"),
        sa.UniqueConstraint("clase", "codigo", name=op.f("uq_catalogo_clase_codigo")),
        sa.CheckConstraint("clase IN ('SEDE', 'AREA', 'TIPO')", name=op.f("ck_catalogo_clase")),
        schema=F,
    )
    op.create_table(
        "unidad",
        sa.Column("id", UUID, nullable=False),
        sa.Column("codigo_qr", sa.String(16), nullable=False),
        sa.Column("codigo", sa.String(32), nullable=True),
        sa.Column("dominio", sa.String(10), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("marca", sa.String(120), nullable=False),
        sa.Column("modelo", sa.String(120), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=True),
        sa.Column("color", sa.String(120), nullable=False),
        sa.Column("nro_motor", sa.String(120), nullable=False),
        sa.Column("nro_chasis", sa.String(120), nullable=False),
        sa.Column("titular", sa.String(120), nullable=False),
        sa.Column("sede", sa.String(120), nullable=False),
        sa.Column("area_asignada", sa.String(120), nullable=False),
        sa.Column("criticidad", sa.String(10), nullable=False),
        sa.Column("tipo_medidor", sa.String(12), nullable=False),
        sa.Column("padre_id", UUID, nullable=True),
        sa.Column("foto_principal_id", UUID, nullable=True),
        sa.Column("creada_en", TS, nullable=False),
        _pk("unidad"),
        _fk("unidad", "padre_id", "unidad"),
        sa.UniqueConstraint("codigo_qr", name=op.f("uq_unidad_codigo_qr")),
        sa.UniqueConstraint("codigo", name=op.f("uq_unidad_codigo")),
        sa.UniqueConstraint("dominio", name=op.f("uq_unidad_dominio")),
        sa.CheckConstraint(
            "estado IN ('BORRADOR', 'ACTIVA', 'INOPERATIVA', 'BAJA')", name=op.f("ck_unidad_estado")
        ),
        sa.CheckConstraint("criticidad IN ('ALTA', 'MEDIA', 'BAJA')", name=op.f("ck_unidad_crit")),
        sa.CheckConstraint(
            "tipo_medidor IN ('ODOMETRO', 'HOROMETRO', 'CALENDARIO')",
            name=op.f("ck_unidad_medidor"),
        ),
        schema=F,
    )
    op.create_index("ix_unidad_estado", "unidad", ["estado"], schema=F)
    op.create_table(
        "procedencia",
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("campo", sa.String(40), nullable=False),
        sa.Column("origen", sa.String(20), nullable=False),
        sa.Column("confianza", sa.Integer(), nullable=False),
        sa.Column("confirmado", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        _pk("procedencia", "unidad_id", "campo"),
        _fk("procedencia", "unidad_id", "unidad"),
        sa.CheckConstraint("confianza BETWEEN 0 AND 100", name=op.f("ck_procedencia_confianza")),
        schema=F,
    )
    op.create_table(
        "evidencia",
        sa.Column("id", UUID, nullable=False),
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("content_type", sa.String(60), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        sa.Column("fecha", TS, nullable=False),
        sa.Column("subida_por", sa.String(120), nullable=False),
        _pk("evidencia"),
        _fk("evidencia", "unidad_id", "unidad"),
        schema=F,
    )
    op.create_index("ix_evidencia_unidad", "evidencia", ["unidad_id"], schema=F)
    op.create_table(
        "documento",
        sa.Column("id", UUID, nullable=False),
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("tipo", sa.String(30), nullable=False),
        sa.Column("emisor", sa.String(120), nullable=False),
        sa.Column("referencia", sa.String(120), nullable=False),
        sa.Column("fecha_vencimiento", sa.Date(), nullable=True),
        sa.Column("evidencia_id", UUID, nullable=True),
        sa.Column("origen", sa.String(20), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        _pk("documento"),
        _fk("documento", "unidad_id", "unidad"),
        _fk("documento", "evidencia_id", "evidencia"),
        sa.CheckConstraint(
            "tipo IN (" + ", ".join(f"'{d}'" for d in DOCUMENTOS) + ")",
            name=op.f("ck_documento_tipo"),
        ),
        schema=F,
    )
    op.create_index("ix_documento_unidad", "documento", ["unidad_id"], schema=F)
    op.create_table(
        "lectura",
        sa.Column("id", UUID, nullable=False),
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("fecha", TS, nullable=False),
        sa.Column("valor", sa.Integer(), nullable=False),
        sa.Column("medidor", sa.String(12), nullable=False),
        sa.Column("origen", sa.String(10), nullable=False),
        sa.Column("evidencia_id", UUID, nullable=True),
        sa.Column("registrado_por", sa.String(120), nullable=False),
        _pk("lectura"),
        _fk("lectura", "unidad_id", "unidad"),
        _fk("lectura", "evidencia_id", "evidencia"),
        sa.CheckConstraint("valor >= 0", name=op.f("ck_lectura_valor")),
        schema=F,
    )
    op.create_index("ix_lectura_unidad_fecha", "lectura", ["unidad_id", "fecha"], schema=F)
    op.create_table(
        "asignacion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("telefono", sa.String(20), nullable=False),
        sa.Column("desde", sa.Date(), nullable=False),
        sa.Column("hasta", sa.Date(), nullable=True),
        _pk("asignacion"),
        _fk("asignacion", "unidad_id", "unidad"),
        schema=F,
    )
    op.create_table(
        "legajo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("fecha", TS, nullable=False),
        sa.Column("tipo", sa.String(30), nullable=False),
        sa.Column("detalle", sa.Text(), nullable=False),
        sa.Column("por", sa.String(120), nullable=False),
        sa.Column("datos", JSONB, nullable=False),
        _pk("legajo"),
        _fk("legajo", "unidad_id", "unidad"),
        schema=F,
    )
    op.create_index("ix_legajo_unidad_fecha", "legajo", ["unidad_id", "fecha"], schema=F)
    op.create_table(
        "poliza_item",
        sa.Column("dominio", sa.String(10), nullable=False),
        sa.Column("aseguradora", sa.String(120), nullable=False),
        sa.Column("poliza", sa.String(120), nullable=False),
        sa.Column("vigencia_hasta", sa.Date(), nullable=True),
        sa.Column("marca", sa.String(120), nullable=False),
        sa.Column("modelo", sa.String(120), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=True),
        _pk("poliza_item", "dominio"),
        schema=F,
    )
    op.create_table(
        "alta_idempotencia",
        sa.Column("clave", sa.String(80), nullable=False),
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        _pk("alta_idempotencia", "clave"),
        _fk("alta_idempotencia", "unidad_id", "unidad"),
        schema=F,
    )
    op.create_table(
        "correlativo",
        sa.Column("prefijo", sa.String(20), nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        _pk("correlativo", "prefijo"),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_correlativo_ultimo")),
        schema=F,
    )
    op.create_table(
        "pedido",
        sa.Column("id", UUID, nullable=False),
        sa.Column("numero", sa.String(16), nullable=False),
        sa.Column("unidad_id", UUID, nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=False),
        sa.Column("origen", sa.String(12), nullable=False),
        sa.Column("prioridad", sa.String(8), nullable=False),
        sa.Column("estado", sa.String(12), nullable=False),
        sa.Column("reportado_por", sa.String(120), nullable=False),
        sa.Column("telefono", sa.String(20), nullable=False),
        sa.Column("evidencias", JSONB, nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("actualizado_en", TS, nullable=True),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        _pk("pedido"),
        _fk("pedido", "unidad_id", "unidad"),
        sa.UniqueConstraint("numero", name=op.f("uq_pedido_numero")),
        sa.CheckConstraint(
            "estado IN ('NUEVA', 'VISTA', 'RESUELTA', 'DESCARTADA')", name=op.f("ck_pedido_estado")
        ),
        sa.CheckConstraint("prioridad IN ('ALTA', 'MEDIA', 'BAJA')", name=op.f("ck_pedido_prio")),
        schema=F,
    )
    op.create_index("ix_pedido_estado", "pedido", ["estado"], schema=F)

    # Datos iniciales: la configuración (valores de fábrica de suite-tarjeta) y los tipos base.
    op.execute(
        sa.text(
            f"INSERT INTO {F}.configuracion (id, oficina_flota, oficinas_consulta, dias_aviso, "
            "criticos, fuente_seguro, telefono_contacto, actualizado_en, actualizado_por) "
            "VALUES (1, '', '{}', CAST(:dias AS jsonb), :criticos, true, '', now(), 'migración')"
        ).bindparams(
            sa.bindparam("criticos", type_=postgresql.ARRAY(sa.String(30))),
            dias=json.dumps(dict.fromkeys(DOCUMENTOS, 30)),
            criticos=["VTV", "SEGURO"],
        )
    )
    for orden, (codigo, nombre, sigla) in enumerate(TIPOS_BASE):
        op.execute(
            sa.text(
                f"INSERT INTO {F}.catalogo (id, clase, codigo, nombre, sigla, activo, orden) "
                "VALUES (:id, 'TIPO', :c, :n, :s, true, :o)"
            ).bindparams(id=uuid.uuid4(), c=codigo, n=nombre, s=sigla, o=orden)
        )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {F} TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {F} TO {ROL_APP};
                -- Se borran: un ítem de configuración sin uso y el listado de la póliza al
                -- reemplazarlo por uno nuevo.
                REVOKE DELETE ON ALL TABLES IN SCHEMA {F} FROM {ROL_APP};
                GRANT DELETE ON {F}.catalogo, {F}.poliza_item TO {ROL_APP};
                -- El legajo es append-only.
                REVOKE UPDATE ON {F}.legajo FROM {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {F} CASCADE")
