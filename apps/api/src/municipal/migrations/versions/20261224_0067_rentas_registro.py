"""Rentas: alta y edición de contribuyentes, inmuebles y comercios, con su documentación.

- ``contribuyente`` suma los datos que carga Rentas, también su condición ante ARCA. Un
  renglón sin nombre es alguien de quien solo se sabe el documento.
- ``inmueble``: lo cargado a mano. Vive aparte de los informes del sistema actual: subir o borrar un
  Excel no lo toca.
- ``comercio``: la inscripción en el Registro Comercial (OTA, art. 23). La habilitación sigue en
  Habilitaciones; ``solicitud_id`` la une sin repetirla.
- ``documento``: archivos de cualquiera de los tres. Se quitan sin borrarlos.
- ``cambio``: quién cambió qué. Solo se agrega.

Revision ID: 0067_rentas_registro
Revises: 0066_rentas_contribuyentes
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0067_rentas_registro"
down_revision: str | None = "0066_rentas_contribuyentes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "rentas"
ROL_APP = "municipal_app"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)

TEXTOS_CONTRIBUYENTE = (
    ("cuit", 11),
    ("nombre", 200),
    ("apellido", 100),
    ("nombres", 100),
    ("razon_social", 200),
    ("naturaleza", 20),
    ("condicion_iva", 25),
    ("categoria_monotributo", 1),
    ("ingresos_brutos", 30),
    ("domicilio", 700),
    ("celular", 40),
    ("telefono", 40),
    ("correo", 255),
    ("representante", 200),
    ("representante_documento", 11),
    ("representante_cargo", 80),
    ("representante_celular", 40),
    ("representante_correo", 255),
    ("observaciones", 1000),
    ("motivo_baja", 300),
    ("actualizado_por", 120),
)
# Los domicilios, por partes. El fiscal y el de avisos en NULL: el mismo que el real.
DOMICILIOS = ("real", "fiscal", "avisos")


def _ubicacion() -> list[sa.Column[Any]]:
    return [
        sa.Column("latitud", sa.Numeric(9, 6), nullable=True),
        sa.Column("longitud", sa.Numeric(9, 6), nullable=True),
    ]


def _control() -> list[sa.Column[Any]]:
    return [
        sa.Column("observaciones", sa.String(1000), nullable=False),
        sa.Column("baja_el", sa.Date(), nullable=True),
        sa.Column("motivo_baja", sa.String(300), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
    ]


def _check_ubicacion(tabla: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        "(latitud IS NULL) = (longitud IS NULL) "
        "AND latitud BETWEEN -90 AND 90 AND longitud BETWEEN -180 AND 180",
        name=op.f(f"ck_{tabla}_ubicacion"),
    )


def upgrade() -> None:
    for nombre, largo in TEXTOS_CONTRIBUYENTE:
        op.add_column(
            "contribuyente",
            sa.Column(nombre, sa.String(largo), nullable=False, server_default=""),
            schema=E,
        )
    for nombre in DOMICILIOS:
        op.add_column(
            "contribuyente", sa.Column(nombre, postgresql.JSONB(), nullable=True), schema=E
        )
    op.add_column(
        "contribuyente",
        sa.Column("riva", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=E,
    )
    op.add_column("contribuyente", sa.Column("baja_el", sa.Date(), nullable=True), schema=E)
    op.add_column(
        "contribuyente",
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        schema=E,
    )
    op.add_column("contribuyente", sa.Column("actualizado_en", TS, nullable=True), schema=E)

    op.create_table(
        "inmueble",
        sa.Column("nomenclatura", sa.String(15), nullable=False),
        sa.Column("domicilio", sa.String(700), nullable=False),
        sa.Column("partes", postgresql.JSONB(), nullable=False),
        sa.Column("distrito", sa.String(20), nullable=False),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("categoria", sa.String(1), nullable=False),
        sa.Column("propiedad_horizontal", sa.Boolean(), nullable=False),
        sa.Column("unidades_excedentes", sa.Integer(), nullable=False),
        sa.Column("subdivision", sa.String(10), nullable=False),
        sa.Column("unidades_resultantes", sa.Integer(), nullable=True),
        sa.Column("consorcio", sa.String(200), nullable=False),
        sa.Column("cloaca", sa.Boolean(), nullable=True),
        sa.Column("superficie", sa.Numeric(12, 2), nullable=True),
        sa.Column("superficie_cubierta", sa.Numeric(12, 2), nullable=True),
        sa.Column("vivienda_unica", sa.Boolean(), nullable=False),
        *_ubicacion(),
        *_control(),
        sa.PrimaryKeyConstraint("nomenclatura", name=op.f("pk_inmueble")),
        sa.CheckConstraint("tipo IN ('', 'edificado', 'baldio')", name=op.f("ck_inmueble_tipo")),
        sa.CheckConstraint("categoria ~ '^[A-F]?$'", name=op.f("ck_inmueble_categoria")),
        sa.CheckConstraint(
            "superficie > 0 AND superficie_cubierta > 0", name=op.f("ck_inmueble_superficie")
        ),
        sa.CheckConstraint(
            "unidades_excedentes >= 0 AND unidades_resultantes > 0",
            name=op.f("ck_inmueble_unidades"),
        ),
        _check_ubicacion("inmueble"),
        schema=E,
    )
    op.create_table(
        "comercio",
        sa.Column("id", UUID, nullable=False),
        sa.Column("contribuyente_id", UUID, nullable=False),
        sa.Column("numero", sa.String(20), nullable=True),
        sa.Column("solicitud_id", UUID, nullable=True),
        sa.Column("nombre", sa.String(200), nullable=False),
        sa.Column("rubro", sa.String(120), nullable=False),
        sa.Column("domicilio", sa.String(700), nullable=False),
        sa.Column("partes", postgresql.JSONB(), nullable=False),
        sa.Column("nomenclatura", sa.String(15), nullable=False),
        sa.Column("modalidad", sa.String(20), nullable=False),
        sa.Column("regimen", sa.String(20), nullable=False),
        sa.Column("zona", sa.String(1), nullable=False),
        sa.Column("inicio_el", sa.Date(), nullable=True),
        sa.Column("inscripto_el", sa.Date(), nullable=True),
        sa.Column("superficie", sa.Numeric(12, 2), nullable=True),
        sa.Column("tenencia", sa.String(10), nullable=False),
        sa.Column("galeria", sa.String(200), nullable=False),
        sa.Column("ingresos", sa.Numeric(18, 2), nullable=True),
        sa.Column("ingresos_mes", sa.Date(), nullable=True),
        sa.Column("declarado_el", sa.Date(), nullable=True),
        sa.Column("estacional", sa.Boolean(), nullable=False),
        sa.Column("alumnos", sa.Integer(), nullable=True),
        sa.Column("libreta_vence_el", sa.Date(), nullable=True),
        sa.Column("manipulacion_vence_el", sa.Date(), nullable=True),
        sa.Column("concesion_hasta", sa.Date(), nullable=True),
        sa.Column("mesas_m2", sa.Numeric(12, 2), nullable=True),
        sa.Column("boxes", sa.Integer(), nullable=False),
        sa.Column("anuncios", postgresql.JSONB(), nullable=False),
        sa.Column("celular", sa.String(40), nullable=False),
        sa.Column("correo", sa.String(255), nullable=False),
        *_ubicacion(),
        *_control(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comercio")),
        sa.UniqueConstraint("numero", name=op.f("uq_comercio_numero")),
        sa.UniqueConstraint("solicitud_id", name=op.f("uq_comercio_solicitud_id")),
        sa.ForeignKeyConstraint(
            ["contribuyente_id"],
            [f"{E}.contribuyente.id"],
            name=op.f("fk_comercio_contribuyente_id_contribuyente"),
        ),
        sa.CheckConstraint(
            "zona ~ '^[AB]?$' AND ingresos >= 0 AND superficie > 0 AND mesas_m2 > 0 AND boxes >= 0",
            name=op.f("ck_comercio_valores"),
        ),
        _check_ubicacion("comercio"),
        schema=E,
    )
    op.create_index(
        op.f("ix_comercio_contribuyente_id"), "comercio", ["contribuyente_id"], schema=E
    )
    op.create_index(op.f("ix_comercio_nomenclatura"), "comercio", ["nomenclatura"], schema=E)

    duenio = "num_nonnulls(contribuyente_id, nomenclatura, comercio_id) = 1"
    propias: tuple[tuple[str, list[sa.Column[Any]]], ...] = (
        (
            "documento",
            [
                sa.Column("descripcion", sa.String(120), nullable=False),
                sa.Column("nombre_archivo", sa.String(160), nullable=False),
                sa.Column("tipo", sa.String(100), nullable=False),
                sa.Column("tamano", sa.Integer(), nullable=False),
                sa.Column("contenido", sa.LargeBinary(), nullable=False),
                sa.Column("subido_en", TS, nullable=False),
                sa.Column("subido_por", sa.String(120), nullable=False),
                sa.Column("quitado_en", TS, nullable=True),
                sa.Column("quitado_por", sa.String(120), nullable=False),
            ],
        ),
        (
            "cambio",
            [
                sa.Column("en", TS, nullable=False),
                sa.Column("por", sa.String(120), nullable=False),
                sa.Column("que", sa.String(200), nullable=False),
                sa.Column("campos", postgresql.JSONB(), nullable=False),
            ],
        ),
    )
    for tabla, columnas in propias:
        op.create_table(
            tabla,
            sa.Column("id", UUID, nullable=False),
            sa.Column("contribuyente_id", UUID, nullable=True),
            sa.Column("nomenclatura", sa.String(15), nullable=True),
            sa.Column("comercio_id", UUID, nullable=True),
            *columnas,
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{tabla}")),
            sa.ForeignKeyConstraint(
                ["contribuyente_id"],
                [f"{E}.contribuyente.id"],
                name=op.f(f"fk_{tabla}_contribuyente_id_contribuyente"),
            ),
            sa.ForeignKeyConstraint(
                ["comercio_id"],
                [f"{E}.comercio.id"],
                name=op.f(f"fk_{tabla}_comercio_id_comercio"),
            ),
            sa.CheckConstraint(duenio, name=op.f(f"ck_{tabla}_de_uno")),
            schema=E,
        )
        for columna in ("contribuyente_id", "nomenclatura", "comercio_id"):
            op.create_index(op.f(f"ix_{tabla}_{columna}"), tabla, [columna], schema=E)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT UPDATE ON {E}.contribuyente TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {E}.inmueble, {E}.comercio TO {ROL_APP};
                GRANT SELECT, INSERT ON {E}.documento, {E}.cambio TO {ROL_APP};
                GRANT UPDATE (quitado_en, quitado_por) ON {E}.documento TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tabla in ("cambio", "documento", "comercio", "inmueble"):
        op.drop_table(tabla, schema=E)
    for columna in ("actualizado_en", "version", "baja_el", "riva", *DOMICILIOS):
        op.drop_column("contribuyente", columna, schema=E)
    for nombre, _ in TEXTOS_CONTRIBUYENTE:
        op.drop_column("contribuyente", nombre, schema=E)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                REVOKE UPDATE ON {E}.contribuyente FROM {ROL_APP};
            END IF;
        END
        $$;
        """
    )
