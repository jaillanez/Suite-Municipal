"""Bancos: libro banco por cuenta del municipio y conciliación con el extracto.

Revision ID: 0012_bancos
Revises: 0011_tesoreria
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_bancos"
down_revision: str | None = "0011_tesoreria"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
B = "bancos"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
TIPOS = (
    "transferencia_recibida",
    "deposito",
    "credito_bancario",
    "pago",
    "debito_bancario",
    "transferencia_salida",
    "transferencia_entrada",
    "cheque_anterior",
)
ORIGENES = ("manual", "pago", "caja", "extracto", "transferencia")


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{destino.split('.')[1]}")
    )


def _lista(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {B}")

    op.create_table(
        "configuracion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tolerancia_dias", sa.Integer(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuracion")),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuracion_fila_unica")),
        sa.CheckConstraint(
            "tolerancia_dias BETWEEN 0 AND 60", name=op.f("ck_configuracion_tolerancia")
        ),
        schema=B,
    )
    # Valor inicial para proponer pares en la conciliación; Tesorería lo cambia en Configuración.
    op.execute(
        f"INSERT INTO {B}.configuracion (id, tolerancia_dias, actualizado_en, actualizado_por) "
        "VALUES (1, 5, now(), 'migración')"
    )

    op.create_table(
        "libro",
        sa.Column("cuenta_id", UUID, nullable=False),
        sa.Column("fecha_inicio", sa.Date(), nullable=False),
        sa.Column("saldo_inicial", IMPORTE, nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("cuenta_id", name=op.f("pk_libro")),
        _fk("libro", "cuenta_id", "tesoreria.cuenta.id"),
        schema=B,
    )

    op.create_table(
        "movimiento",
        sa.Column("id", UUID, nullable=False),
        sa.Column("cuenta_id", UUID, nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("tipo", sa.String(30), nullable=False),
        sa.Column("sentido", sa.String(10), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("concepto", sa.String(200), nullable=False),
        sa.Column("comprobante", sa.String(40), nullable=False),
        sa.Column("origen", sa.String(20), nullable=False),
        sa.Column("pago_id", UUID, nullable=True),
        sa.Column("deposito_id", UUID, nullable=True),
        sa.Column("par_id", UUID, nullable=True),
        sa.Column("anulado", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulado_por", sa.String(120), nullable=True),
        sa.Column("anulado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_movimiento")),
        _fk("movimiento", "cuenta_id", "tesoreria.cuenta.id"),
        _fk("movimiento", "pago_id", "tesoreria.pago.id"),
        sa.CheckConstraint(f"tipo IN ({_lista(TIPOS)})", name=op.f("ck_movimiento_tipo")),
        sa.CheckConstraint("sentido IN ('ingreso', 'egreso')", name=op.f("ck_movimiento_sentido")),
        sa.CheckConstraint(f"origen IN ({_lista(ORIGENES)})", name=op.f("ck_movimiento_origen")),
        sa.CheckConstraint("importe > 0", name=op.f("ck_movimiento_importe_positivo")),
        sa.CheckConstraint(
            "(origen = 'pago') = (pago_id IS NOT NULL)", name=op.f("ck_movimiento_pago")
        ),
        schema=B,
    )
    op.create_index("ix_movimiento_cuenta_fecha", "movimiento", ["cuenta_id", "fecha"], schema=B)
    op.create_index(
        "uq_movimiento_pago",
        "movimiento",
        ["pago_id"],
        unique=True,
        schema=B,
        postgresql_where=sa.text("pago_id IS NOT NULL"),
    )

    op.create_table(
        "extracto",
        sa.Column("id", UUID, nullable=False),
        sa.Column("cuenta_id", UUID, nullable=False),
        sa.Column("desde", sa.Date(), nullable=False),
        sa.Column("hasta", sa.Date(), nullable=False),
        sa.Column("saldo_inicial", IMPORTE, nullable=False),
        sa.Column("saldo_final", IMPORTE, nullable=False),
        sa.Column("cerrado", sa.Boolean(), nullable=False),
        sa.Column("saldo_libro", IMPORTE, nullable=True),
        sa.Column("ingresos_pendientes", IMPORTE, nullable=True),
        sa.Column("egresos_pendientes", IMPORTE, nullable=True),
        sa.Column("cerrado_por", sa.String(120), nullable=True),
        sa.Column("cerrado_en", TS, nullable=True),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extracto")),
        _fk("extracto", "cuenta_id", "tesoreria.cuenta.id"),
        sa.CheckConstraint("hasta >= desde", name=op.f("ck_extracto_periodo")),
        sa.CheckConstraint(
            "NOT cerrado OR (saldo_libro IS NOT NULL AND cerrado_en IS NOT NULL)",
            name=op.f("ck_extracto_cierre"),
        ),
        schema=B,
    )
    # Uno abierto por cuenta: se concilia período tras período.
    op.create_index(
        "uq_extracto_abierto_por_cuenta",
        "extracto",
        ["cuenta_id"],
        unique=True,
        schema=B,
        postgresql_where=sa.text("NOT cerrado"),
    )

    op.create_table(
        "renglon",
        sa.Column("id", UUID, nullable=False),
        sa.Column("extracto_id", UUID, nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("concepto", sa.String(200), nullable=False),
        sa.Column("comprobante", sa.String(40), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("movimiento_id", UUID, nullable=True),
        sa.Column("automatico", sa.Boolean(), nullable=False),
        sa.Column("conciliado_por", sa.String(120), nullable=True),
        sa.Column("conciliado_en", TS, nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_renglon")),
        _fk("renglon", "extracto_id", f"{B}.extracto.id"),
        _fk("renglon", "movimiento_id", f"{B}.movimiento.id"),
        sa.CheckConstraint("importe <> 0", name=op.f("ck_renglon_importe")),
        schema=B,
    )
    op.create_index("ix_renglon_extracto", "renglon", ["extracto_id", "orden"], schema=B)
    # Un movimiento del libro concilia con un solo renglón del banco.
    op.create_index(
        "uq_renglon_movimiento",
        "renglon",
        ["movimiento_id"],
        unique=True,
        schema=B,
        postgresql_where=sa.text("movimiento_id IS NOT NULL"),
    )

    op.create_table(
        "extracto_pendiente",
        sa.Column("extracto_id", UUID, nullable=False),
        sa.Column("movimiento_id", UUID, nullable=False),
        sa.PrimaryKeyConstraint("extracto_id", "movimiento_id", name=op.f("pk_extracto_pendiente")),
        _fk("extracto_pendiente", "extracto_id", f"{B}.extracto.id"),
        _fk("extracto_pendiente", "movimiento_id", f"{B}.movimiento.id"),
        schema=B,
    )

    # Los pagos que Tesorería ya registró pasan al libro de su cuenta (egreso por el neto).
    op.execute(
        f"""
        INSERT INTO {B}.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto,
            comprobante, origen, pago_id, anulado, motivo_anulacion, anulado_por, anulado_en,
            creado_por, creado_en)
        SELECT p.id, p.cuenta_id, p.fecha, 'pago', 'egreso', p.neto,
            left('Pago a ' || l.proveedor_nombre || ' (orden de pago n.º ' || o.numero || '/'
                 || o.anio || ')', 200),
            left(CASE p.medio WHEN 'cheque' THEN 'Cheque ' ELSE 'Transf. ' END || p.comprobante,
                 40),
            'pago', p.id, p.anulado, p.motivo_anulacion, p.anulado_por, p.anulado_en,
            p.creado_por, p.creado_en
        FROM tesoreria.pago p
        JOIN tesoreria.orden_pago_linea l ON l.id = p.linea_id
        JOIN tesoreria.orden_pago o ON o.id = p.orden_pago_id
        WHERE p.neto > 0
        """
    )

    # Los movimientos y renglones no se borran: se anulan o se desconcilian.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT USAGE ON SCHEMA {B} TO {ROL_APP};
                GRANT SELECT, UPDATE ON {B}.configuracion TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {B}.libro TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {B}.movimiento TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE ON {B}.extracto TO {ROL_APP};
                GRANT SELECT, INSERT, UPDATE, DELETE ON {B}.renglon TO {ROL_APP};
                GRANT SELECT, INSERT ON {B}.extracto_pendiente TO {ROL_APP};
                REVOKE DELETE ON {B}.configuracion, {B}.libro, {B}.movimiento, {B}.extracto,
                    {B}.extracto_pendiente FROM {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {B} CASCADE")
