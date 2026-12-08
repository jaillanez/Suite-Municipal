"""Habilitaciones comerciales, traídas de suite-tarjeta: solicitud pública con papeles,
bandeja del área, provisoria, prórroga, inspección (resultado cargado a mano), definitiva,
decreto con el número que da la Intendencia, certificado y verificación pública.

Las rutas de inspección y la app del inspector siguen en suite-tarjeta.

Revision ID: 0024_habilitaciones
Revises: 0023_flota
Create Date: 2026-12-08
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024_habilitaciones"
down_revision: str | None = "0023_flota"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
H = "habilitaciones"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)

# Texto de fábrica (el de suite-tarjeta, con el municipio). Se cambia en Configuración.
PLANTILLA = (
    "DECRETO N.º {numero}/{anio}\n\n"
    "Rivadavia, San Juan, {fecha}.\n\n"
    'VISTO la solicitud de habilitación comercial del establecimiento "{nombre}", '
    "rubro {rubro}, sito en {domicilio}, y CONSIDERANDO que se ha cumplido con el trámite y la "
    "inspección correspondientes,\n\n"
    "EL INTENDENTE MUNICIPAL DE RIVADAVIA DECRETA:\n"
    "Artículo 1.º: Otorgar la habilitación comercial definitiva al establecimiento mencionado.\n"
    "Artículo 2.º: Regístrese, comuníquese y archívese.\n\n"
    "____________________\n{firmante}"
)
# Papeles que pide hoy el formulario de suite-tarjeta (nombre, descripción, obligatorio).
DOCUMENTOS = (
    ("Fotocopia de DNI del titular", "Frente y dorso.", True),
    ("Constancia de CUIT", "De AFIP/ARCA.", True),
    (
        "Título de propiedad o contrato de alquiler del local",
        "El que corresponda según si el local es propio o alquilado.",
        True,
    ),
    (
        "Boleta de Contribución sobre Inmuebles",
        "De donde también se saca la nomenclatura catastral (arriba a la derecha).",
        True,
    ),
    ("Plano o croquis del local", "Puede ser un croquis a mano con las medidas.", False),
)


def _pk(tabla: str, *cols: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint(*(cols or ("id",)), name=op.f(f"pk_{tabla}"))


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [f"{H}.{destino}.id"], name=op.f(f"fk_{tabla}_{columna}_{destino}")
    )


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {H}")

    op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("oficina_comercio", sa.String(12), nullable=False),
        sa.Column("oficinas_consulta", postgresql.ARRAY(sa.String(12)), nullable=False),
        sa.Column("provisoria_dias", sa.Integer(), nullable=False),
        sa.Column("permite_prorroga", sa.Boolean(), nullable=False),
        sa.Column("prorroga_dias", sa.Integer(), nullable=False),
        sa.Column("max_prorrogas", sa.Integer(), nullable=False),
        sa.Column("al_vencer_caduca", sa.Boolean(), nullable=False),
        sa.Column("inspeccion_obligatoria", sa.Boolean(), nullable=False),
        sa.Column("dias_subsanar", sa.Integer(), nullable=False),
        sa.Column("definitiva_vence", sa.Boolean(), nullable=False),
        sa.Column("definitiva_vigencia_dias", sa.Integer(), nullable=False),
        sa.Column("aviso_previo_dias", sa.Integer(), nullable=False),
        sa.Column("plantilla_decreto", sa.Text(), nullable=False),
        sa.Column("plantilla_version", sa.Integer(), nullable=False),
        sa.Column("firmante", sa.String(200), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        _pk("configuracion"),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_unica")),
        schema=H,
    )
    op.create_table(
        "calle",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(200), nullable=False),
        sa.Column("activa", sa.Boolean(), nullable=False),
        _pk("calle"),
        schema=H,
    )
    op.create_table(
        "rubro",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        _pk("rubro"),
        schema=H,
    )
    op.create_table(
        "requisito",
        sa.Column("id", UUID, nullable=False),
        sa.Column("rubro_id", UUID, nullable=False),
        sa.Column("texto", sa.String(300), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        _pk("requisito"),
        _fk("requisito", "rubro_id", "rubro"),
        schema=H,
    )
    op.create_table(
        "documento_requerido",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(200), nullable=False),
        sa.Column("descripcion", sa.String(300), nullable=False),
        sa.Column("obligatorio", sa.Boolean(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        _pk("documento_requerido"),
        schema=H,
    )
    op.create_table(
        "correlativo",
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        _pk("correlativo", "anio"),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_correlativo_ultimo")),
        schema=H,
    )
    op.create_table(
        "solicitud",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("estado", sa.String(30), nullable=False),
        sa.Column("origen", sa.String(10), nullable=False),
        sa.Column("titular_nombre", sa.String(120), nullable=False),
        sa.Column("titular_apellido", sa.String(120), nullable=False),
        sa.Column("dni", sa.String(10), nullable=False),
        sa.Column("razon_social", sa.String(200), nullable=False),
        sa.Column("nombre_fantasia", sa.String(200), nullable=False),
        sa.Column("calle", sa.String(200), nullable=False),
        sa.Column("numero_puerta", sa.String(20), nullable=False),
        sa.Column("nomenclatura_catastral", sa.String(12), nullable=False),
        sa.Column("rubro", sa.String(120), nullable=False),
        sa.Column("telefono", sa.String(40), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("tomada_por", sa.String(120), nullable=False),
        sa.Column("tomada_en", TS, nullable=True),
        sa.Column("enlace_hash", sa.String(64), nullable=False),
        sa.Column("enlace_vence_en", TS, nullable=False),
        sa.Column("presentada_en", TS, nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        _pk("solicitud"),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_solicitud_anio_numero")),
        sa.UniqueConstraint("enlace_hash", name=op.f("uq_solicitud_enlace_hash")),
        sa.CheckConstraint(
            "estado IN ('RECIBIDA', 'EN_REVISION', 'FALTA_DOCUMENTACION', 'APROBADA', 'RECHAZADA')",
            name=op.f("ck_solicitud_estado"),
        ),
        sa.CheckConstraint("origen IN ('WEB', 'MANUAL')", name=op.f("ck_solicitud_origen")),
        schema=H,
    )
    op.create_index("ix_solicitud_estado", "solicitud", ["estado"], schema=H)
    op.create_table(
        "solicitud_archivo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("solicitud_id", UUID, nullable=False),
        sa.Column("documento_id", UUID, nullable=True),
        sa.Column("nombre_documento", sa.String(200), nullable=False),
        sa.Column("nombre_archivo", sa.String(160), nullable=False),
        sa.Column("tipo", sa.String(60), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        sa.Column("vigente", sa.Boolean(), nullable=False),
        sa.Column("subido_en", TS, nullable=False),
        sa.Column("subido_por", sa.String(120), nullable=False),
        _pk("solicitud_archivo"),
        _fk("solicitud_archivo", "solicitud_id", "solicitud"),
        _fk("solicitud_archivo", "documento_id", "documento_requerido"),
        schema=H,
    )
    op.create_index(
        "ix_solicitud_archivo_solicitud", "solicitud_archivo", ["solicitud_id"], schema=H
    )
    op.create_table(
        "solicitud_historial",
        sa.Column("id", UUID, nullable=False),
        sa.Column("solicitud_id", UUID, nullable=False),
        sa.Column("estado_anterior", sa.String(30), nullable=False),
        sa.Column("estado_nuevo", sa.String(30), nullable=False),
        sa.Column("detalle", sa.Text(), nullable=False),
        sa.Column("por", sa.String(120), nullable=False),
        sa.Column("fecha", TS, nullable=False),
        _pk("solicitud_historial"),
        _fk("solicitud_historial", "solicitud_id", "solicitud"),
        schema=H,
    )
    op.create_table(
        "habilitacion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("codigo", sa.String(20), nullable=False),
        sa.Column("estado", sa.String(30), nullable=False),
        sa.Column("solicitud_id", UUID, nullable=False),
        sa.Column("nombre", sa.String(200), nullable=False),
        sa.Column("rubro", sa.String(120), nullable=False),
        sa.Column("domicilio", sa.String(240), nullable=False),
        sa.Column("provisoria_en", sa.Date(), nullable=False),
        sa.Column("definitiva_en", sa.Date(), nullable=True),
        sa.Column("vence_el", sa.Date(), nullable=True),
        sa.Column("prorrogas_usadas", sa.Integer(), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("subsanar_hasta", sa.Date(), nullable=True),
        sa.Column("inspeccion_conforme", sa.Boolean(), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        _pk("habilitacion"),
        _fk("habilitacion", "solicitud_id", "solicitud"),
        sa.UniqueConstraint("codigo", name=op.f("uq_habilitacion_codigo")),
        sa.UniqueConstraint("solicitud_id", name=op.f("uq_habilitacion_solicitud_id")),
        sa.CheckConstraint(
            "estado IN ('PROVISORIA', 'CON_OBSERVACIONES', 'DEFINITIVA', 'SIN_EFECTO')",
            name=op.f("ck_habilitacion_estado"),
        ),
        sa.CheckConstraint("prorrogas_usadas >= 0", name=op.f("ck_habilitacion_prorrogas")),
        schema=H,
    )
    op.create_index("ix_habilitacion_estado", "habilitacion", ["estado"], schema=H)
    op.create_table(
        "inspeccion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("habilitacion_id", UUID, nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("inspector", sa.String(120), nullable=False),
        sa.Column("conforme", sa.Boolean(), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("acta_nombre", sa.String(160), nullable=False),
        sa.Column("acta_tipo", sa.String(60), nullable=False),
        sa.Column("acta", sa.LargeBinary(), nullable=True),
        sa.Column("registrada_por", sa.String(120), nullable=False),
        sa.Column("registrada_en", TS, nullable=False),
        _pk("inspeccion"),
        _fk("inspeccion", "habilitacion_id", "habilitacion"),
        schema=H,
    )
    op.create_table(
        "habilitacion_historial",
        sa.Column("id", UUID, nullable=False),
        sa.Column("habilitacion_id", UUID, nullable=False),
        sa.Column("estado_anterior", sa.String(30), nullable=False),
        sa.Column("estado_nuevo", sa.String(30), nullable=False),
        sa.Column("detalle", sa.Text(), nullable=False),
        sa.Column("por", sa.String(120), nullable=False),
        sa.Column("fecha", TS, nullable=False),
        _pk("habilitacion_historial"),
        _fk("habilitacion_historial", "habilitacion_id", "habilitacion"),
        schema=H,
    )
    op.create_table(
        "decreto",
        sa.Column("id", UUID, nullable=False),
        sa.Column("habilitacion_id", UUID, nullable=False),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("firmante", sa.String(200), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("plantilla_version", sa.Integer(), nullable=False),
        sa.Column("deja_sin_efecto_id", UUID, nullable=True),
        sa.Column("registrado_por", sa.String(120), nullable=False),
        sa.Column("registrado_en", TS, nullable=False),
        _pk("decreto"),
        _fk("decreto", "habilitacion_id", "habilitacion"),
        _fk("decreto", "deja_sin_efecto_id", "decreto"),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_decreto_anio_numero")),
        sa.CheckConstraint("tipo IN ('OTORGA', 'BAJA')", name=op.f("ck_decreto_tipo")),
        sa.CheckConstraint("numero > 0", name=op.f("ck_decreto_numero")),
        schema=H,
    )

    # Los nombres de las listas no se repiten aunque cambien mayúsculas.
    for tabla in ("calle", "rubro", "documento_requerido"):
        op.create_index(
            f"uq_{tabla}_nombre", tabla, [sa.text("lower(nombre)")], unique=True, schema=H
        )

    # Datos iniciales: los plazos de fábrica de suite-tarjeta y los papeles que pide hoy.
    op.execute(
        sa.text(
            f"INSERT INTO {H}.configuracion (id, oficina_comercio, oficinas_consulta, "
            "provisoria_dias, permite_prorroga, prorroga_dias, max_prorrogas, al_vencer_caduca, "
            "inspeccion_obligatoria, dias_subsanar, definitiva_vence, definitiva_vigencia_dias, "
            "aviso_previo_dias, plantilla_decreto, plantilla_version, firmante, actualizado_en, "
            "actualizado_por) VALUES (1, '', '{}', 15, true, 15, 1, false, true, 30, false, 0, "
            "5, :plantilla, 1, '', now(), 'migración')"
        ).bindparams(plantilla=PLANTILLA)
    )
    for orden, (nombre, descripcion, obligatorio) in enumerate(DOCUMENTOS):
        op.execute(
            sa.text(
                f"INSERT INTO {H}.documento_requerido "
                "(id, nombre, descripcion, obligatorio, activo, orden) "
                "VALUES (:id, :n, :d, :o, true, :orden)"
            ).bindparams(id=uuid.uuid4(), n=nombre, d=descripcion, o=obligatorio, orden=orden)
        )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {H} TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {H} TO {ROL_APP};
                REVOKE DELETE ON ALL TABLES IN SCHEMA {H} FROM {ROL_APP};
                -- Historiales, inspecciones y decretos son append-only.
                REVOKE UPDATE ON {H}.solicitud_historial, {H}.habilitacion_historial,
                    {H}.inspeccion, {H}.decreto FROM {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {H} CASCADE")
