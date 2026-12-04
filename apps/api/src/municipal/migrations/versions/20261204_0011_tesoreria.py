"""Tesorería: orden de pago (Contaduría), intervención concomitante (Auditoría), pago con
retenciones y recibo (Tesorería).

Revision ID: 0011_tesoreria
Revises: 0010_recepcion
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_tesoreria"
down_revision: str | None = "0010_recepcion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
T = "tesoreria"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
ALICUOTA = sa.Numeric(7, 4)


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{destino.split('.')[1]}")
    )


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {T}")

    op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("oficina_tesoreria", sa.String(12), nullable=False),
        sa.Column("cuit_agente", sa.String(11), nullable=False),
        sa.Column("inscripcion_agente", sa.String(40), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuracion")),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_fila_unica")),
        _fk("configuracion", "oficina_tesoreria", "expedientes.oficina.codigo"),
        schema=T,
    )
    # TES = «Tesorería Municipal», sembrada en la etapa 6. Los datos del agente los carga
    # Tesorería desde la aplicación: no se inventan.
    op.execute(
        f"INSERT INTO {T}.configuracion (id, oficina_tesoreria, cuit_agente, inscripcion_agente, "
        "actualizado_en, actualizado_por) VALUES (1, 'TES', '', '', now(), 'migración')"
    )

    op.create_table(
        "numerador",
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("ultimo", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("tipo", "anio", name=op.f("pk_numerador")),
        sa.CheckConstraint("tipo IN ('orden_pago', 'certificado')", name=op.f("ck_numerador_tipo")),
        sa.CheckConstraint("ultimo >= 0", name=op.f("ck_numerador_ultimo")),
        schema=T,
    )

    op.create_table(
        "cuenta",
        sa.Column("id", UUID, nullable=False),
        sa.Column("banco", sa.String(80), nullable=False),
        sa.Column("numero", sa.String(40), nullable=False),
        sa.Column("denominacion", sa.String(120), nullable=False),
        sa.Column("activa", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cuenta")),
        sa.UniqueConstraint("banco", "numero", name=op.f("uq_cuenta_banco_numero")),
        schema=T,
    )

    op.create_table(
        "tipo_retencion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("organismo", sa.String(120), nullable=False),
        sa.Column("alicuota", ALICUOTA, nullable=False),
        sa.Column("minimo_mensual", IMPORTE, nullable=False),
        sa.Column("activa", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tipo_retencion")),
        sa.UniqueConstraint("nombre", name=op.f("uq_tipo_retencion_nombre")),
        sa.CheckConstraint(
            "alicuota > 0 AND alicuota <= 100", name=op.f("ck_tipo_retencion_alicuota")
        ),
        sa.CheckConstraint("minimo_mensual >= 0", name=op.f("ck_tipo_retencion_minimo")),
        schema=T,
    )

    op.create_table(
        "orden_pago",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("vencimiento", sa.Date(), nullable=True),
        sa.Column("expediente_id", UUID, nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("compromiso_id", UUID, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("anulada", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulada_por", sa.String(120), nullable=True),
        sa.Column("anulada_en", TS, nullable=True),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orden_pago")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_orden_pago_numero")),
        _fk("orden_pago", "expediente_id", "expedientes.expediente.id"),
        _fk("orden_pago", "preventiva_id", "gasto.preventiva.id"),
        _fk("orden_pago", "compromiso_id", "gasto.compromiso.id"),
        sa.CheckConstraint("numero > 0", name=op.f("ck_orden_pago_numero_positivo")),
        sa.CheckConstraint("importe > 0", name=op.f("ck_orden_pago_importe_positivo")),
        schema=T,
    )
    op.create_index(
        "uq_orden_pago_vigente_por_compromiso",
        "orden_pago",
        ["compromiso_id"],
        unique=True,
        schema=T,
        postgresql_where=sa.text("NOT anulada"),
    )

    op.create_table(
        "orden_pago_linea",
        sa.Column("id", UUID, nullable=False),
        sa.Column("orden_pago_id", UUID, nullable=False),
        sa.Column("factura_id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("medio", sa.String(20), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orden_pago_linea")),
        sa.UniqueConstraint(
            "orden_pago_id", "factura_id", name=op.f("uq_orden_pago_linea_factura")
        ),
        _fk("orden_pago_linea", "orden_pago_id", f"{T}.orden_pago.id"),
        _fk("orden_pago_linea", "factura_id", "gasto.factura.id"),
        _fk("orden_pago_linea", "proveedor_id", "proveedores.proveedor.id"),
        sa.CheckConstraint(
            "medio IN ('cheque', 'transferencia')", name=op.f("ck_orden_pago_linea_medio")
        ),
        sa.CheckConstraint("importe > 0", name=op.f("ck_orden_pago_linea_importe_positivo")),
        schema=T,
    )

    op.create_table(
        "pago",
        sa.Column("id", UUID, nullable=False),
        sa.Column("linea_id", UUID, nullable=False),
        sa.Column("orden_pago_id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("medio", sa.String(20), nullable=False),
        sa.Column("cuenta_id", UUID, nullable=False),
        sa.Column("comprobante", sa.String(40), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("retenciones", IMPORTE, nullable=False),
        sa.Column("neto", IMPORTE, nullable=False),
        sa.Column("recibo_numero", sa.String(40), nullable=False),
        sa.Column("recibo_fecha", sa.Date(), nullable=True),
        sa.Column("recibo_por", sa.String(120), nullable=True),
        sa.Column("recibo_en", TS, nullable=True),
        sa.Column("anulado", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pago")),
        _fk("pago", "linea_id", f"{T}.orden_pago_linea.id"),
        _fk("pago", "orden_pago_id", f"{T}.orden_pago.id"),
        _fk("pago", "proveedor_id", "proveedores.proveedor.id"),
        _fk("pago", "cuenta_id", f"{T}.cuenta.id"),
        sa.CheckConstraint("medio IN ('cheque', 'transferencia')", name=op.f("ck_pago_medio")),
        sa.CheckConstraint(
            "importe > 0 AND retenciones >= 0 AND neto >= 0 AND neto = importe - retenciones",
            name=op.f("ck_pago_importes"),
        ),
        schema=T,
    )
    op.create_index(
        "uq_pago_vigente_por_linea",
        "pago",
        ["linea_id"],
        unique=True,
        schema=T,
        postgresql_where=sa.text("NOT anulado"),
    )
    op.create_index("ix_pago_proveedor_fecha", "pago", ["proveedor_id", "fecha"], schema=T)

    op.create_table(
        "retencion",
        sa.Column("id", UUID, nullable=False),
        sa.Column("pago_id", UUID, nullable=False),
        sa.Column("tipo_id", UUID, nullable=False),
        sa.Column("tipo_nombre", sa.String(120), nullable=False),
        sa.Column("organismo", sa.String(120), nullable=False),
        sa.Column("alicuota", ALICUOTA, nullable=False),
        sa.Column("minimo_mensual", IMPORTE, nullable=False),
        sa.Column("base", IMPORTE, nullable=False),
        sa.Column("acumulado_previo", IMPORTE, nullable=False),
        sa.Column("retenido_previo", IMPORTE, nullable=False),
        sa.Column("calculado", IMPORTE, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("motivo_ajuste", sa.Text(), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("certificado", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retencion")),
        sa.UniqueConstraint("pago_id", "tipo_id", name=op.f("uq_retencion_pago_tipo")),
        sa.UniqueConstraint("anio", "certificado", name=op.f("uq_retencion_certificado")),
        _fk("retencion", "pago_id", f"{T}.pago.id"),
        _fk("retencion", "tipo_id", f"{T}.tipo_retencion.id"),
        sa.CheckConstraint("importe >= 0 AND calculado >= 0", name=op.f("ck_retencion_importes")),
        sa.CheckConstraint(
            "(importe > 0) = (certificado IS NOT NULL)", name=op.f("ck_retencion_certificado")
        ),
        schema=T,
    )

    # Auditoría: la intervención concomitante, sobre la orden de pago, con la misma numeración.
    op.add_column("intervencion", sa.Column("orden_pago_id", UUID, nullable=True), schema="gasto")
    op.create_foreign_key(
        op.f("fk_intervencion_orden_pago_id_orden_pago"),
        "intervencion",
        "orden_pago",
        ["orden_pago_id"],
        ["id"],
        source_schema="gasto",
        referent_schema=T,
    )
    op.drop_constraint(op.f("ck_intervencion_caracter"), "intervencion", schema="gasto")
    op.create_check_constraint(
        op.f("ck_intervencion_caracter"),
        "intervencion",
        "(caracter = 'preventiva' AND orden_pago_id IS NULL) OR "
        "(caracter = 'concomitante' AND orden_pago_id IS NOT NULL)",
        schema="gasto",
    )

    # La orden y sus renglones no se modifican (solo se anulan); pagos: anulación y recibo.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {T} TO {ROL_APP};
                GRANT SELECT, UPDATE ON {T}.configuracion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {T}.numerador TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {T}.cuenta TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {T}.tipo_retencion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {T}.orden_pago TO {ROL_APP};
                GRANT SELECT, INSERT ON {T}.orden_pago_linea TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {T}.pago TO {ROL_APP};
                GRANT SELECT, INSERT ON {T}.retencion TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM gasto.intervencion WHERE caracter = 'concomitante'")
    op.drop_constraint(op.f("ck_intervencion_caracter"), "intervencion", schema="gasto")
    op.create_check_constraint(
        op.f("ck_intervencion_caracter"),
        "intervencion",
        "caracter IN ('preventiva')",
        schema="gasto",
    )
    op.drop_constraint(
        op.f("fk_intervencion_orden_pago_id_orden_pago"), "intervencion", schema="gasto"
    )
    op.drop_column("intervencion", "orden_pago_id", schema="gasto")
    op.execute(f"DROP SCHEMA {T} CASCADE")
