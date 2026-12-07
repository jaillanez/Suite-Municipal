"""Retenciones con versiones por vigencia (pedido del municipio, 07/12/2026).

La legislación de retenciones (Ingresos Brutos de la DGR de San Juan; Ganancias, IVA y otras de
ARCA) cambia seguido. La alícuota, el mínimo mensual y la base de cálculo dejan de estar en la
retención y pasan a `tesoreria.retencion_version`, cada una con su período de vigencia (desde un
día y hasta otro, o sin fin) y la norma que la respalda. Cada pago usa la versión vigente a su
fecha y la retención practicada guarda qué versión se usó.

Datos existentes: cada retención cargada pasa a tener una versión con su alícuota y su mínimo,
base «total de la factura» (como se calculaba), vigente desde el primer pago que la usó o desde
el día en que se cargó (lo que sea anterior) y sin fin. Las retenciones ya practicadas quedan
vinculadas a esa versión.

El pago guarda además el importe sin IVA de la factura cuando alguna versión lo necesita (base
«importe sin IVA» o «solo el IVA»).

Revision ID: 0019_retenciones_vigencias
Revises: 0018_numeracion_expedientes
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019_retenciones_vigencias"
down_revision: str | None = "0018_numeracion_expedientes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
T = "tesoreria"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
ALICUOTA = sa.Numeric(7, 4)


def upgrade() -> None:
    op.create_table(
        "retencion_version",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tipo_id", UUID, nullable=False),
        sa.Column("desde", sa.Date(), nullable=False),
        sa.Column("hasta", sa.Date(), nullable=True),
        sa.Column("alicuota", ALICUOTA, nullable=False),
        sa.Column("minimo_mensual", IMPORTE, nullable=False),
        sa.Column("base", sa.String(12), nullable=False),
        sa.Column("norma", sa.String(200), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.Column("actualizada_por", sa.String(120), nullable=False),
        sa.Column("actualizada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retencion_version")),
        sa.ForeignKeyConstraint(
            ["tipo_id"],
            [f"{T}.tipo_retencion.id"],
            name=op.f("fk_retencion_version_tipo_id_tipo_retencion"),
        ),
        sa.UniqueConstraint("tipo_id", "desde", name=op.f("uq_retencion_version_tipo_desde")),
        sa.CheckConstraint(
            "alicuota > 0 AND alicuota <= 100", name=op.f("ck_retencion_version_alicuota")
        ),
        sa.CheckConstraint("minimo_mensual >= 0", name=op.f("ck_retencion_version_minimo")),
        sa.CheckConstraint(
            "base IN ('total', 'sin_iva', 'iva')", name=op.f("ck_retencion_version_base")
        ),
        sa.CheckConstraint(
            "hasta IS NULL OR hasta >= desde", name=op.f("ck_retencion_version_periodo")
        ),
        schema=T,
    )
    op.create_index(
        op.f("ix_retencion_version_tipo_id"), "retencion_version", ["tipo_id"], schema=T
    )

    # Una versión por cada retención cargada, con los valores que tiene hoy.
    op.execute(
        f"""
        INSERT INTO {T}.retencion_version (
            id, tipo_id, desde, hasta, alicuota, minimo_mensual, base, norma, observaciones,
            creada_por, creada_en, actualizada_por, actualizada_en
        )
        SELECT
            gen_random_uuid(), t.id,
            LEAST(
                (t.actualizado_en AT TIME ZONE 'America/Argentina/San_Juan')::date,
                COALESCE(
                    (SELECT min(p.fecha) FROM {T}.retencion r
                     JOIN {T}.pago p ON p.id = r.pago_id WHERE r.tipo_id = t.id),
                    (t.actualizado_en AT TIME ZONE 'America/Argentina/San_Juan')::date
                )
            ),
            NULL, t.alicuota, t.minimo_mensual, 'total', '',
            'Versión inicial: alícuota y mínimo que tenía antes de las versiones.',
            t.actualizado_por, t.actualizado_en, t.actualizado_por, t.actualizado_en
        FROM {T}.tipo_retencion t
        """
    )

    op.add_column("retencion", sa.Column("version_id", UUID, nullable=True), schema=T)
    op.add_column(
        "retencion",
        sa.Column("base_calculo", sa.String(12), nullable=False, server_default="total"),
        schema=T,
    )
    op.alter_column("retencion", "base_calculo", server_default=None, schema=T)
    op.create_foreign_key(
        op.f("fk_retencion_version_id_retencion_version"),
        "retencion",
        "retencion_version",
        ["version_id"],
        ["id"],
        source_schema=T,
        referent_schema=T,
    )
    op.create_index(op.f("ix_retencion_version_id"), "retencion", ["version_id"], schema=T)
    op.execute(
        f"""
        UPDATE {T}.retencion r SET version_id = v.id
        FROM {T}.retencion_version v WHERE v.tipo_id = r.tipo_id
        """
    )
    op.alter_column("retencion", "version_id", nullable=False, schema=T)

    op.add_column("pago", sa.Column("importe_sin_iva", IMPORTE, nullable=True), schema=T)
    op.create_check_constraint(
        op.f("ck_pago_importe_sin_iva"),
        "pago",
        "importe_sin_iva IS NULL OR (importe_sin_iva > 0 AND importe_sin_iva <= importe)",
        schema=T,
    )

    op.drop_constraint(op.f("ck_tipo_retencion_alicuota"), "tipo_retencion", schema=T)
    op.drop_constraint(op.f("ck_tipo_retencion_minimo"), "tipo_retencion", schema=T)
    op.drop_column("tipo_retencion", "alicuota", schema=T)
    op.drop_column("tipo_retencion", "minimo_mensual", schema=T)

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {T}.retencion_version TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # La retención vuelve a tener una sola alícuota y un solo mínimo: los de su última versión.
    op.add_column("tipo_retencion", sa.Column("alicuota", ALICUOTA, nullable=True), schema=T)
    op.add_column("tipo_retencion", sa.Column("minimo_mensual", IMPORTE, nullable=True), schema=T)
    op.execute(
        f"""
        UPDATE {T}.tipo_retencion t SET alicuota = v.alicuota, minimo_mensual = v.minimo_mensual
        FROM (
            SELECT DISTINCT ON (tipo_id) tipo_id, alicuota, minimo_mensual
            FROM {T}.retencion_version ORDER BY tipo_id, desde DESC
        ) v
        WHERE v.tipo_id = t.id
        """
    )
    # Una retención sin versiones (no debería haber) queda dada de baja con 0,0001 %.
    op.execute(
        f"""
        UPDATE {T}.tipo_retencion SET alicuota = 0.0001, minimo_mensual = 0, activa = false
        WHERE alicuota IS NULL
        """
    )
    op.alter_column("tipo_retencion", "alicuota", nullable=False, schema=T)
    op.alter_column("tipo_retencion", "minimo_mensual", nullable=False, schema=T)
    op.create_check_constraint(
        op.f("ck_tipo_retencion_alicuota"),
        "tipo_retencion",
        "alicuota > 0 AND alicuota <= 100",
        schema=T,
    )
    op.create_check_constraint(
        op.f("ck_tipo_retencion_minimo"), "tipo_retencion", "minimo_mensual >= 0", schema=T
    )

    op.drop_constraint(op.f("ck_pago_importe_sin_iva"), "pago", schema=T)
    op.drop_column("pago", "importe_sin_iva", schema=T)
    op.drop_index(op.f("ix_retencion_version_id"), "retencion", schema=T)
    op.drop_constraint(op.f("fk_retencion_version_id_retencion_version"), "retencion", schema=T)
    op.drop_column("retencion", "base_calculo", schema=T)
    op.drop_column("retencion", "version_id", schema=T)
    op.drop_table("retencion_version", schema=T)
