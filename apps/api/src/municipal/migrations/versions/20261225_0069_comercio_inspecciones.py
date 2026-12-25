"""Comercio completo: callejero, padrón comercial, rutas de inspección e inspectores.

Lo que hasta acá seguía en suite-tarjeta (decisión del 25/12/2026, reemplaza la del 08/12):

- ``calle`` suma cardinal, numeración, ubicación y nombre normalizado; ``calle_variante`` guarda
  cómo la escribe la gente. Ahora puede haber dos calles con el mismo nombre y distinto cardinal.
- ``padron`` con sus notas, fotos y cambios.
- ``inspector`` (la persona que sale a la calle, con su credencial), ``ruta``, ``parada``,
  ``relevamiento`` y ``relevamiento_foto``, ``item_control`` (la lista de control).
- ``derivacion``: lo que Atención al Vecino (Riva+) pide ir a mirar. El reclamo sigue allá.
- La habilitación recuerda si se la mandó a inspeccionar.

Notas, cambios, visitas y sus fotos son append-only.

Revision ID: 0069_comercio_inspecciones
Revises: 0068_rentas_comercio
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from municipal.modules.habilitaciones.domain.callejero import nombre_normalizado, tipo_via

revision: str = "0069_comercio_inspecciones"
down_revision: str | None = "0068_rentas_comercio"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
H = "habilitaciones"
UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB
TS = sa.DateTime(timezone=True)
NUEVAS = (
    "derivacion",
    "relevamiento_foto",
    "parada",
    "relevamiento",
    "ruta",
    "inspector",
    "item_control",
    "padron_cambio",
    "padron_foto",
    "padron_nota",
    "padron",
    "calle_variante",
)


def _texto(nombre: str, largo: int | None = None) -> sa.Column[str]:
    tipo = sa.String(largo) if largo else sa.Text()
    return sa.Column(nombre, tipo, nullable=False, server_default="")


def _bool(nombre: str, inicial: bool) -> sa.Column[bool]:
    return sa.Column(
        nombre, sa.Boolean(), nullable=False, server_default=sa.true() if inicial else sa.false()
    )


def _punto() -> tuple[sa.Column[float], sa.Column[float]]:
    return (
        sa.Column("lat", sa.Float(53), nullable=True),
        sa.Column("lon", sa.Float(53), nullable=True),
    )


def _ref(nombre: str, tabla: str, *, nula: bool = False) -> sa.Column[Any]:
    return sa.Column(nombre, UUID, sa.ForeignKey(f"{H}.{tabla}.id"), nullable=nula)


def _id() -> sa.Column[Any]:
    return sa.Column("id", UUID, primary_key=True)


def _instante(nombre: str, *, nulo: bool = False) -> sa.Column[Any]:
    return sa.Column(nombre, TS, nullable=nulo)


def _indice(tabla: str, *columnas: str) -> None:
    op.create_index(f"ix_{tabla}_{columnas[0]}", tabla, list(columnas), schema=H)


def upgrade() -> None:
    _callejero()
    _padron()
    _inspecciones()
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {H} TO {ROL_APP};
                REVOKE DELETE ON ALL TABLES IN SCHEMA {H} FROM {ROL_APP};
                REVOKE UPDATE ON {H}.solicitud_historial, {H}.habilitacion_historial,
                    {H}.inspeccion, {H}.decreto, {H}.padron_nota, {H}.padron_cambio,
                    {H}.relevamiento, {H}.relevamiento_foto FROM {ROL_APP};
            END IF;
        END
        $$
        """
    )


def _callejero() -> None:
    for columna in (
        _texto("nombre_normalizado", 200),
        sa.Column("tipo_via", sa.String(20), nullable=False, server_default="CALLE"),
        sa.Column("cardinal", sa.String(10), nullable=False, server_default="SIN"),
        sa.Column("numero_min", sa.Integer(), nullable=True),
        sa.Column("numero_max", sa.Integer(), nullable=True),
        _bool("rango_aproximado", False),
        *_punto(),
        sa.Column("origen", sa.String(20), nullable=False, server_default="MANUAL"),
    ):
        op.add_column("calle", columna, schema=H)
    con = op.get_bind()
    for fila in con.execute(sa.text(f"SELECT id, nombre FROM {H}.calle")).all():  # noqa: S608
        con.execute(
            sa.text(f"UPDATE {H}.calle SET nombre_normalizado = :n, tipo_via = :t WHERE id = :i"),  # noqa: S608
            {"n": nombre_normalizado(fila.nombre), "t": tipo_via(fila.nombre), "i": fila.id},
        )
    op.drop_index("uq_calle_nombre", "calle", schema=H)
    op.create_index(
        "uq_calle_nombre", "calle", [sa.text("lower(nombre)"), "cardinal"], unique=True, schema=H
    )
    _indice("calle", "nombre_normalizado", "cardinal")
    op.create_table(
        "calle_variante",
        _id(),
        _ref("calle_id", "calle"),
        sa.Column("normalizada", sa.String(200), nullable=False, unique=True),
        _texto("original"),
        sa.Column("origen", sa.String(20), nullable=False),
        sa.Column("confirmada_por", sa.String(120), nullable=True),
        _instante("confirmada_en", nulo=True),
        _texto("justificacion"),
        sa.Column("impacto", sa.Integer(), nullable=False, server_default="0"),
        _instante("creada_en"),
        schema=H,
    )
    _indice("calle_variante", "calle_id")


def _padron() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "padron",
        _id(),
        sa.Column("inscripcion", sa.String(80), nullable=False, unique=True),
        _texto("cuit", 13),
        _texto("razon_social", 200),
        _texto("nombre_titular", 200),
        _texto("nombre_fantasia", 200),
        _texto("rubro", 120),
        _texto("localidad", 80),
        _texto("domicilio_declarado"),
        _texto("domicilio_encontrado"),
        _bool("revisar_domicilio", False),
        _texto("nomenclatura", 12),
        sa.Column("nomenclatura_registrada_en", sa.Date(), nullable=True),
        _texto("telefono", 40),
        *_punto(),
        _texto("instagram"),
        _texto("facebook"),
        _texto("web"),
        _texto("whatsapp", 40),
        _bool("investigado", False),
        _bool("posible_nuevo", False),
        sa.Column("origen", sa.String(20), nullable=False, server_default="PADRON"),
        sa.Column("procedencia", JSONB(), nullable=False, server_default="{}"),
        _texto("busqueda"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        _instante("creado_en"),
        _instante("actualizado_en"),
        schema=H,
    )
    op.execute(f"CREATE INDEX ix_padron_busqueda ON {H}.padron USING gin (busqueda gin_trgm_ops)")
    for tabla, columnas in (
        ("padron_nota", (sa.Column("texto", sa.Text(), nullable=False),)),
        ("padron_cambio", (sa.Column("accion", sa.String(40), nullable=False), _texto("detalle"))),
        (
            "padron_foto",
            (
                sa.Column("tipo", sa.String(60), nullable=False),
                sa.Column("contenido", sa.LargeBinary(), nullable=False),
                _instante("quitada_en", nulo=True),
                _texto("quitada_por", 120),
            ),
        ),
    ):
        op.create_table(
            tabla,
            _id(),
            _ref("padron_id", "padron"),
            *columnas,
            _texto("por", 120),
            _instante("fecha"),
            schema=H,
        )
        _indice(tabla, "padron_id")


def _inspecciones() -> None:
    op.create_table(
        "item_control",
        _id(),
        sa.Column("texto", sa.String(200), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False, server_default="0"),
        _bool("activo", True),
        _instante("creado_en"),
        schema=H,
    )
    op.create_table(
        "inspector",
        _id(),
        sa.Column("nombre", sa.String(120), nullable=False),
        # Correo con el que ingresa. Vacío: persona traída de suite-tarjeta, todavía sin usuario.
        _texto("email", 254),
        _bool("activo", True),
        sa.Column("credencial_codigo", sa.String(64), nullable=True, unique=True),
        _instante("credencial_vence_en", nulo=True),
        _texto("foto_tipo", 60),
        sa.Column("foto", sa.LargeBinary(), nullable=True),
        _instante("actualizado_en"),
        _texto("actualizado_por", 120),
        schema=H,
    )
    op.create_index(
        "uq_inspector_email",
        "inspector",
        ["email"],
        unique=True,
        schema=H,
        postgresql_where=sa.text("email <> ''"),
    )
    op.create_table(
        "ruta",
        _id(),
        sa.Column("nombre", sa.String(160), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        _ref("inspector_id", "inspector", nula=True),
        sa.Column("estado", sa.String(20), nullable=False),
        _texto("creada_por", 120),
        _instante("creada_en"),
        _instante("cerrada_en", nulo=True),
        sa.Column("resumen", JSONB(), nullable=True),
        schema=H,
    )
    _indice("ruta", "fecha")
    # Un inspector tiene una sola ruta abierta por día, aunque dos personas armen a la vez.
    op.create_index(
        "uq_ruta_abierta",
        "ruta",
        ["inspector_id", "fecha"],
        unique=True,
        schema=H,
        postgresql_where=sa.text("estado <> 'cerrada' AND inspector_id IS NOT NULL"),
    )
    op.create_table(
        "relevamiento",
        _id(),
        sa.Column("clave", sa.String(80), nullable=False, unique=True),
        _ref("padron_id", "padron", nula=True),
        _texto("inscripcion", 80),
        _ref("inspector_id", "inspector"),
        _instante("fecha_visita"),
        *_punto(),
        sa.Column("datos", JSONB(), nullable=False, server_default="{}"),
        sa.Column("firma_estado", sa.String(20), nullable=False),
        _texto("firma_texto"),
        _texto("firma_version", 40),
        _texto("firmante_nombre", 200),
        _texto("firmante_dni", 20),
        _texto("firma_motivo"),
        _instante("firmado_en", nulo=True),
        _instante("recibido_en"),
        schema=H,
    )
    _indice("relevamiento", "padron_id")
    _indice("relevamiento", "inspector_id", "fecha_visita")
    op.create_table(
        "relevamiento_foto",
        _id(),
        _ref("relevamiento_id", "relevamiento"),
        sa.Column("tipo_foto", sa.String(20), nullable=False),
        sa.Column("tipo", sa.String(60), nullable=False),
        sa.Column("contenido", sa.LargeBinary(), nullable=False),
        _instante("recibida_en"),
        sa.UniqueConstraint("relevamiento_id", "tipo_foto", name="uq_relevamiento_foto"),
        schema=H,
    )
    op.create_table(
        "derivacion",
        _id(),
        sa.Column("externo_id", sa.String(80), nullable=False, unique=True),
        _texto("codigo", 40),
        sa.Column("detalle", sa.Text(), nullable=False),
        _texto("referencia", 200),
        _texto("domicilio", 300),
        *_punto(),
        sa.Column("estado", sa.String(20), nullable=False, server_default="PENDIENTE"),
        _instante("recibida_en"),
        _instante("inspeccionada_en", nulo=True),
        schema=H,
    )
    op.create_table(
        "parada",
        _id(),
        _ref("ruta_id", "ruta"),
        sa.Column("orden", sa.Integer(), nullable=False),
        _ref("padron_id", "padron", nula=True),
        _ref("habilitacion_id", "habilitacion", nula=True),
        _ref("derivacion_id", "derivacion", nula=True),
        _texto("inscripcion", 80),
        _texto("nombre", 200),
        _texto("domicilio", 300),
        _texto("calle", 200),
        sa.Column("numero", sa.Integer(), nullable=True),
        sa.Column("cardinal", sa.String(10), nullable=False, server_default="SIN"),
        *_punto(),
        sa.Column("precision", sa.String(20), nullable=False),
        _texto("motivo"),
        sa.Column("resultado", sa.String(20), nullable=True),
        sa.Column("conforme", sa.Boolean(), nullable=True),
        _texto("observaciones"),
        _ref("relevamiento_id", "relevamiento", nula=True),
        _instante("marcada_en", nulo=True),
        schema=H,
    )
    for referencia in ("ruta_id", "habilitacion_id", "padron_id", "derivacion_id"):
        _indice("parada", referencia)

    op.add_column("habilitacion", _ref("padron_id", "padron", nula=True), schema=H)
    op.add_column("habilitacion", _instante("inspeccion_pedida_en", nulo=True), schema=H)
    op.add_column("solicitud", _ref("padron_id", "padron", nula=True), schema=H)
    for columna in (
        _texto("descargo_oficina", 200),
        _texto("descargo_horario", 200),
        _texto("descargo_contacto", 200),
        sa.Column("inspector_sin_senal_horas", sa.Integer(), nullable=False, server_default="12"),
    ):
        op.add_column("configuracion", columna, schema=H)


def downgrade() -> None:
    con = op.get_bind()
    repetidas = con.execute(
        sa.text(f"SELECT 1 FROM {H}.calle GROUP BY lower(nombre) HAVING count(*) > 1 LIMIT 1")  # noqa: S608
    ).first()
    if repetidas:
        raise RuntimeError(
            "Hay calles con el mismo nombre y distinto cardinal: la versión anterior no las admite."
        )
    for nombre in (
        "descargo_oficina",
        "descargo_horario",
        "descargo_contacto",
        "inspector_sin_senal_horas",
    ):
        op.drop_column("configuracion", nombre, schema=H)
    op.drop_column("solicitud", "padron_id", schema=H)
    op.drop_column("habilitacion", "inspeccion_pedida_en", schema=H)
    op.drop_column("habilitacion", "padron_id", schema=H)
    for tabla in ("parada", *(t for t in NUEVAS if t != "parada")):
        op.drop_table(tabla, schema=H)
    op.drop_index("ix_calle_nombre_normalizado", "calle", schema=H)
    op.drop_index("uq_calle_nombre", "calle", schema=H)
    for columna in (
        "origen",
        "lon",
        "lat",
        "rango_aproximado",
        "numero_max",
        "numero_min",
        "cardinal",
        "tipo_via",
        "nombre_normalizado",
    ):
        op.drop_column("calle", columna, schema=H)
    op.create_index("uq_calle_nombre", "calle", [sa.text("lower(nombre)")], unique=True, schema=H)
    # pg_trgm queda: la puede estar usando otra cosa y no guarda datos.
