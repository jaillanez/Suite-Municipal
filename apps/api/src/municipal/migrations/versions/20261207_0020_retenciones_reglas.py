"""Retenciones según la normativa: conceptos, condiciones del proveedor, escalas, mínimos, tope y
certificados de exclusión (pedido del municipio, 07/12/2026).

Una alícuota y un mínimo por versión no alcanzan: la RG 830 de ARCA (Ganancias) fija, por cada
concepto, una alícuota para inscriptos y otra para no inscriptos, un monto no sujeto mensual,
escalas por tramos y un importe mínimo de retención; Ingresos Brutos cambia la alícuota según la
condición del proveedor. Cada retención tiene ahora:

- `retencion_condicion`: condiciones del proveedor que distingue (por ejemplo, inscripto o no);
- `retencion_concepto`: conceptos (con su código de régimen, por ejemplo 78);
- `retencion_regla`: por versión, concepto y condición, cómo se calcula (alícuota, escala o no
  se retiene), monto no sujeto mensual, importe mínimo de retención, tope por pago y base;
- `retencion_tramo`: los tramos de una escala (desde, hasta, fijo, porcentaje).

Y cada proveedor: `proveedor_retencion` (su condición y concepto habitual en cada retención) y
`retencion_exclusion` (certificados de exclusión o de no retención con su porcentaje y vigencia).

Datos existentes: cada retención recibe la condición «General» y el concepto «General», y cada
versión una regla con la alícuota, el mínimo y la base que tenía. Esas tres columnas salen de la
versión. La retención practicada guarda además concepto, condición, modo, mínimo de retención,
porcentaje de exclusión y la cuenta en palabras.

Revision ID: 0020_retenciones_reglas
Revises: 0019_retenciones_vigencias
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020_retenciones_reglas"
down_revision: str | None = "0019_retenciones_vigencias"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
T = "tesoreria"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
PORCENTAJE = sa.Numeric(7, 4)


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{destino.split('.')[1]}")
    )


def upgrade() -> None:
    for tabla, extra in (
        ("retencion_condicion", []),
        ("retencion_concepto", [sa.Column("codigo", sa.String(20), nullable=False)]),
    ):
        op.create_table(
            tabla,
            sa.Column("id", UUID, nullable=False),
            sa.Column("tipo_id", UUID, nullable=False),
            *extra,
            sa.Column("nombre", sa.String(160), nullable=False),
            sa.Column("activo", sa.Boolean(), nullable=False),
            sa.Column("actualizado_por", sa.String(120), nullable=False),
            sa.Column("actualizado_en", TS, nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{tabla}")),
            _fk(tabla, "tipo_id", f"{T}.tipo_retencion.id"),
            sa.UniqueConstraint("tipo_id", "nombre", name=op.f(f"uq_{tabla}_tipo_nombre")),
            schema=T,
        )

    op.create_table(
        "retencion_regla",
        sa.Column("id", UUID, nullable=False),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("concepto_id", UUID, nullable=False),
        sa.Column("condicion_id", UUID, nullable=False),
        sa.Column("modo", sa.String(12), nullable=False),
        sa.Column("alicuota", PORCENTAJE, nullable=True),
        sa.Column("minimo_no_sujeto", IMPORTE, nullable=False),
        sa.Column("minimo_retencion", IMPORTE, nullable=False),
        sa.Column("tope", IMPORTE, nullable=True),
        sa.Column("base", sa.String(12), nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retencion_regla")),
        _fk("retencion_regla", "version_id", f"{T}.retencion_version.id"),
        _fk("retencion_regla", "concepto_id", f"{T}.retencion_concepto.id"),
        _fk("retencion_regla", "condicion_id", f"{T}.retencion_condicion.id"),
        sa.UniqueConstraint(
            "version_id",
            "concepto_id",
            "condicion_id",
            name=op.f("uq_retencion_regla_version_concepto_condicion"),
        ),
        sa.CheckConstraint(
            "modo IN ('alicuota', 'escala', 'no_retiene')", name=op.f("ck_retencion_regla_modo")
        ),
        sa.CheckConstraint(
            "(modo = 'alicuota') = (alicuota IS NOT NULL)", name=op.f("ck_retencion_regla_alicuota")
        ),
        sa.CheckConstraint(
            "alicuota IS NULL OR (alicuota > 0 AND alicuota <= 100)",
            name=op.f("ck_retencion_regla_alicuota_rango"),
        ),
        sa.CheckConstraint(
            "minimo_no_sujeto >= 0 AND minimo_retencion >= 0 AND (tope IS NULL OR tope > 0)",
            name=op.f("ck_retencion_regla_montos"),
        ),
        sa.CheckConstraint(
            "base IN ('total', 'sin_iva', 'iva')", name=op.f("ck_retencion_regla_base")
        ),
        schema=T,
    )
    op.create_index(
        op.f("ix_retencion_regla_version_id"), "retencion_regla", ["version_id"], schema=T
    )

    op.create_table(
        "retencion_tramo",
        sa.Column("id", UUID, nullable=False),
        sa.Column("regla_id", UUID, nullable=False),
        sa.Column("desde", IMPORTE, nullable=False),
        sa.Column("hasta", IMPORTE, nullable=True),
        sa.Column("fijo", IMPORTE, nullable=False),
        sa.Column("porcentaje", PORCENTAJE, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retencion_tramo")),
        sa.ForeignKeyConstraint(
            ["regla_id"],
            [f"{T}.retencion_regla.id"],
            name=op.f("fk_retencion_tramo_regla_id_retencion_regla"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("regla_id", "desde", name=op.f("uq_retencion_tramo_regla_desde")),
        sa.CheckConstraint(
            "desde >= 0 AND (hasta IS NULL OR hasta > desde) AND fijo >= 0 "
            "AND porcentaje >= 0 AND porcentaje <= 100",
            name=op.f("ck_retencion_tramo_valores"),
        ),
        schema=T,
    )
    op.create_index(op.f("ix_retencion_tramo_regla_id"), "retencion_tramo", ["regla_id"], schema=T)

    op.create_table(
        "proveedor_retencion",
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("tipo_id", UUID, nullable=False),
        sa.Column("condicion_id", UUID, nullable=False),
        sa.Column("concepto_id", UUID, nullable=True),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("proveedor_id", "tipo_id", name=op.f("pk_proveedor_retencion")),
        _fk("proveedor_retencion", "proveedor_id", "proveedores.proveedor.id"),
        _fk("proveedor_retencion", "tipo_id", f"{T}.tipo_retencion.id"),
        _fk("proveedor_retencion", "condicion_id", f"{T}.retencion_condicion.id"),
        _fk("proveedor_retencion", "concepto_id", f"{T}.retencion_concepto.id"),
        schema=T,
    )

    op.create_table(
        "retencion_exclusion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("tipo_id", UUID, nullable=False),
        sa.Column("numero", sa.String(60), nullable=False),
        sa.Column("porcentaje", PORCENTAJE, nullable=False),
        sa.Column("desde", sa.Date(), nullable=False),
        sa.Column("hasta", sa.Date(), nullable=True),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retencion_exclusion")),
        _fk("retencion_exclusion", "proveedor_id", "proveedores.proveedor.id"),
        _fk("retencion_exclusion", "tipo_id", f"{T}.tipo_retencion.id"),
        sa.CheckConstraint(
            "porcentaje > 0 AND porcentaje <= 100", name=op.f("ck_retencion_exclusion_porcentaje")
        ),
        sa.CheckConstraint(
            "hasta IS NULL OR hasta >= desde", name=op.f("ck_retencion_exclusion_periodo")
        ),
        schema=T,
    )
    op.create_index(
        op.f("ix_retencion_exclusion_proveedor_id"),
        "retencion_exclusion",
        ["proveedor_id", "tipo_id"],
        schema=T,
    )

    # Lo que ya estaba cargado: condición y concepto «General» y una regla por versión.
    for tabla, extra_col, extra_val in (
        ("retencion_condicion", "", ""),
        ("retencion_concepto", ", codigo", ", ''"),
    ):
        op.execute(
            f"""
            INSERT INTO {T}.{tabla} (id, tipo_id{extra_col}, nombre, activo, actualizado_por,
                actualizado_en)
            SELECT gen_random_uuid(), t.id{extra_val}, 'General', true, t.actualizado_por,
                t.actualizado_en
            FROM {T}.tipo_retencion t
            """
        )
    op.execute(
        f"""
        INSERT INTO {T}.retencion_regla (id, version_id, concepto_id, condicion_id, modo, alicuota,
            minimo_no_sujeto, minimo_retencion, tope, base, actualizado_por, actualizado_en)
        SELECT gen_random_uuid(), v.id, cp.id, cd.id, 'alicuota', v.alicuota, v.minimo_mensual, 0,
            NULL, v.base, v.actualizada_por, v.actualizada_en
        FROM {T}.retencion_version v
        JOIN {T}.retencion_concepto cp ON cp.tipo_id = v.tipo_id AND cp.nombre = 'General'
        JOIN {T}.retencion_condicion cd ON cd.tipo_id = v.tipo_id AND cd.nombre = 'General'
        """
    )
    for c in ("ck_retencion_version_alicuota", "ck_retencion_version_minimo"):
        op.drop_constraint(op.f(c), "retencion_version", schema=T)
    op.drop_constraint(op.f("ck_retencion_version_base"), "retencion_version", schema=T)
    for col in ("alicuota", "minimo_mensual", "base"):
        op.drop_column("retencion_version", col, schema=T)

    # La retención practicada: con qué concepto, condición y cuenta se calculó.
    nuevas: tuple[sa.Column[Any], ...] = (
        sa.Column("concepto_id", UUID, nullable=True),
        sa.Column("condicion_id", UUID, nullable=True),
        sa.Column("concepto_nombre", sa.String(200), nullable=False, server_default=""),
        sa.Column("condicion_nombre", sa.String(160), nullable=False, server_default=""),
        sa.Column("modo", sa.String(12), nullable=False, server_default="alicuota"),
        sa.Column("minimo_retencion", IMPORTE, nullable=False, server_default="0"),
        sa.Column("tope", IMPORTE, nullable=True),
        sa.Column("exclusion", PORCENTAJE, nullable=False, server_default="0"),
        sa.Column("detalle", sa.Text(), nullable=False, server_default=""),
    )
    for nueva in nuevas:
        op.add_column("retencion", nueva, schema=T)
    for col in (
        "concepto_nombre",
        "condicion_nombre",
        "modo",
        "minimo_retencion",
        "exclusion",
        "detalle",
    ):
        op.alter_column("retencion", col, server_default=None, schema=T)
    # Las ya practicadas quedan con el concepto y la condición «General» de su retención.
    op.execute(
        f"""
        UPDATE {T}.retencion r SET concepto_id = cp.id, condicion_id = cd.id,
            concepto_nombre = cp.nombre, condicion_nombre = cd.nombre
        FROM {T}.retencion_concepto cp, {T}.retencion_condicion cd
        WHERE cp.tipo_id = r.tipo_id AND cp.nombre = 'General'
          AND cd.tipo_id = r.tipo_id AND cd.nombre = 'General'
        """
    )
    # La alícuota de una retención por escala no es una sola.
    op.alter_column("retencion", "alicuota", nullable=True, schema=T)
    op.create_foreign_key(
        op.f("fk_retencion_concepto_id_retencion_concepto"),
        "retencion",
        "retencion_concepto",
        ["concepto_id"],
        ["id"],
        source_schema=T,
        referent_schema=T,
    )
    op.create_foreign_key(
        op.f("fk_retencion_condicion_id_retencion_condicion"),
        "retencion",
        "retencion_condicion",
        ["condicion_id"],
        ["id"],
        source_schema=T,
        referent_schema=T,
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {T}.retencion_condicion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {T}.retencion_concepto TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {T}.retencion_regla TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {T}.retencion_tramo TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {T}.proveedor_retencion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {T}.retencion_exclusion TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"UPDATE {T}.retencion SET alicuota = 0.0001 WHERE alicuota IS NULL")
    op.alter_column("retencion", "alicuota", nullable=False, schema=T)
    op.drop_constraint(op.f("fk_retencion_condicion_id_retencion_condicion"), "retencion", schema=T)
    op.drop_constraint(op.f("fk_retencion_concepto_id_retencion_concepto"), "retencion", schema=T)
    for col in (
        "concepto_id",
        "condicion_id",
        "concepto_nombre",
        "condicion_nombre",
        "modo",
        "minimo_retencion",
        "tope",
        "exclusion",
        "detalle",
    ):
        op.drop_column("retencion", col, schema=T)

    # La versión vuelve a tener una sola alícuota, mínimo y base: los de su primera regla con
    # alícuota (o 0,0001 % si no tenía ninguna).
    op.add_column("retencion_version", sa.Column("alicuota", PORCENTAJE, nullable=True), schema=T)
    op.add_column(
        "retencion_version", sa.Column("minimo_mensual", IMPORTE, nullable=True), schema=T
    )
    op.add_column("retencion_version", sa.Column("base", sa.String(12), nullable=True), schema=T)
    op.execute(
        f"""
        UPDATE {T}.retencion_version v
        SET alicuota = r.alicuota, minimo_mensual = r.minimo_no_sujeto, base = r.base
        FROM (
            SELECT DISTINCT ON (version_id) version_id, alicuota, minimo_no_sujeto, base
            FROM {T}.retencion_regla WHERE modo = 'alicuota'
            ORDER BY version_id, actualizado_en
        ) r
        WHERE r.version_id = v.id
        """
    )
    op.execute(
        f"""
        UPDATE {T}.retencion_version
        SET alicuota = COALESCE(alicuota, 0.0001), minimo_mensual = COALESCE(minimo_mensual, 0),
            base = COALESCE(base, 'total')
        """
    )
    for col in ("alicuota", "minimo_mensual", "base"):
        op.alter_column("retencion_version", col, nullable=False, schema=T)
    op.create_check_constraint(
        op.f("ck_retencion_version_alicuota"),
        "retencion_version",
        "alicuota > 0 AND alicuota <= 100",
        schema=T,
    )
    op.create_check_constraint(
        op.f("ck_retencion_version_minimo"), "retencion_version", "minimo_mensual >= 0", schema=T
    )
    op.create_check_constraint(
        op.f("ck_retencion_version_base"),
        "retencion_version",
        "base IN ('total', 'sin_iva', 'iva')",
        schema=T,
    )

    op.drop_table("retencion_exclusion", schema=T)
    op.drop_table("proveedor_retencion", schema=T)
    op.drop_table("retencion_tramo", schema=T)
    op.drop_table("retencion_regla", schema=T)
    op.drop_table("retencion_concepto", schema=T)
    op.drop_table("retencion_condicion", schema=T)
