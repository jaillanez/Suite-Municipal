"""Flujos por tipo de trámite (plan aprobado el 11/12/2026, etapa A).

- ``tipo_tramite``: Compra, Pago… Se carga «Compra»; los demás los crea el usuario.
- ``flujo`` + ``flujo_paso``: recorrido de oficinas de cada tipo, con versión. Cada expediente queda
  atado a la versión con la que empezó (``expediente.flujo_id``) y al paso en que está
  (``expediente.paso_actual``).
- ``pase.paso_hacia`` y ``pase.devolucion``: a qué paso lleva el pase y si es una devolución.
- Actuaciones nuevas: «aprobacion» (el OK de una oficina) y «devolucion».

El flujo de Compra sale del circuito aprobado del expediente 8192-D-2026 (oficinas tomadas de la
configuración de Compras, Gasto y Tesorería). Los expedientes que ya existen quedan sin tipo y
siguen funcionando como antes.

Revision ID: 0029_flujos_expediente
Revises: 0028_modelos_texto
Create Date: 2026-12-11
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0029_flujos_expediente"
down_revision: str | None = "0028_modelos_texto"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
ROL_APP = "municipal_app"
TS = sa.DateTime(timezone=True)
FIRMA = "migración (flujo de Compra del Expte 8192-D-2026)"

TIPOS_VIEJOS = "'nota', 'pase', 'archivo', 'desarchivo'"
TIPOS_NUEVOS = "'nota', 'pase', 'archivo', 'desarchivo', 'aprobacion', 'devolucion'"


def _oficinas_configuradas() -> dict[str, str]:
    con = op.get_bind()
    fila_c = con.execute(sa.text("SELECT oficina_compras FROM compras.configuracion")).first()
    fila_g = con.execute(
        sa.text(
            "SELECT oficina_contaduria, oficina_hacienda, oficina_auditoria, oficina_legal, "
            "oficina_intendencia, oficina_suministro FROM gasto.configuracion"
        )
    ).first()
    fila_t = con.execute(sa.text("SELECT oficina_tesoreria FROM tesoreria.configuracion")).first()
    of = {
        "compras": fila_c[0] if fila_c else "COMP",
        "contaduria": fila_g[0] if fila_g else "CONT",
        "hacienda": fila_g[1] if fila_g else "SHAC",
        "auditoria": fila_g[2] if fila_g else "AUD",
        "legal": fila_g[3] if fila_g else "LEG",
        "intendencia": fila_g[4] if fila_g else "INT",
        "suministro": fila_g[5] if fila_g else "SUM",
        "tesoreria": fila_t[0] if fila_t else "TES",
    }
    return of


def _r(requisito: str, oficina: str | None = None) -> dict[str, str]:
    return {"requisito": requisito, **({"oficina": oficina} if oficina else {})}


def upgrade() -> None:
    op.create_table(
        "tipo_tramite",
        sa.Column("codigo", sa.String(12), nullable=False),
        sa.Column("nombre", sa.String(80), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", TS, nullable=False),
        sa.Column("actualizado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("codigo", name=op.f("pk_tipo_tramite")),
        sa.UniqueConstraint("nombre", name=op.f("uq_tipo_tramite_nombre")),
        schema=E,
    )
    op.create_table(
        "flujo",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tipo_codigo", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("creado_en", TS, nullable=False),
        sa.Column("creado_por", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_flujo")),
        sa.ForeignKeyConstraint(
            ["tipo_codigo"],
            [f"{E}.tipo_tramite.codigo"],
            name=op.f("fk_flujo_tipo_codigo_tipo_tramite"),
        ),
        sa.UniqueConstraint("tipo_codigo", "version", name=op.f("uq_flujo_tipo_version")),
        schema=E,
    )
    op.create_table(
        "flujo_paso",
        sa.Column("flujo_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        # NULL = la oficina que inicia el expediente.
        sa.Column("oficina_codigo", sa.String(12), nullable=True),
        sa.Column("tarea", sa.String(200), nullable=False),
        sa.Column("requisitos", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("flujo_id", "orden", name=op.f("pk_flujo_paso")),
        sa.ForeignKeyConstraint(
            ["flujo_id"], [f"{E}.flujo.id"], name=op.f("fk_flujo_paso_flujo_id_flujo")
        ),
        sa.ForeignKeyConstraint(
            ["oficina_codigo"],
            [f"{E}.oficina.codigo"],
            name=op.f("fk_flujo_paso_oficina_codigo_oficina"),
        ),
        sa.CheckConstraint("orden >= 1", name=op.f("ck_flujo_paso_orden")),
        schema=E,
    )
    op.add_column("expediente", sa.Column("tipo_codigo", sa.String(12)), schema=E)
    op.add_column("expediente", sa.Column("flujo_id", postgresql.UUID(as_uuid=True)), schema=E)
    op.add_column("expediente", sa.Column("paso_actual", sa.Integer()), schema=E)
    op.create_foreign_key(
        op.f("fk_expediente_tipo_codigo_tipo_tramite"),
        "expediente",
        "tipo_tramite",
        ["tipo_codigo"],
        ["codigo"],
        source_schema=E,
        referent_schema=E,
    )
    op.create_foreign_key(
        op.f("fk_expediente_flujo_id_flujo"),
        "expediente",
        "flujo",
        ["flujo_id"],
        ["id"],
        source_schema=E,
        referent_schema=E,
    )
    op.create_check_constraint(
        op.f("ck_expediente_flujo_completo"),
        "expediente",
        "(tipo_codigo IS NULL AND flujo_id IS NULL AND paso_actual IS NULL) OR "
        "(tipo_codigo IS NOT NULL AND flujo_id IS NOT NULL AND paso_actual IS NOT NULL)",
        schema=E,
    )
    op.add_column("pase", sa.Column("paso_hacia", sa.Integer()), schema=E)
    op.add_column(
        "pase",
        sa.Column("devolucion", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=E,
    )
    op.drop_constraint(op.f("ck_actuacion_tipo"), "actuacion", schema=E, type_="check")
    op.create_check_constraint(
        op.f("ck_actuacion_tipo"), "actuacion", f"tipo IN ({TIPOS_NUEVOS})", schema=E
    )

    # --- Tipo Compra con su flujo ---------------------------------------------------------------
    of = _oficinas_configuradas()
    ahora = datetime.now(UTC)
    con = op.get_bind()
    con.execute(
        sa.text(
            f"INSERT INTO {E}.tipo_tramite (codigo, nombre, activo, actualizado_en, "
            "actualizado_por) VALUES ('COMPRA', 'Compra', true, :t, :f)"
        ),
        {"t": ahora, "f": FIRMA},
    )
    id_flujo = uuid.uuid4()
    con.execute(
        sa.text(
            f"INSERT INTO {E}.flujo (id, tipo_codigo, version, creado_en, creado_por) "
            "VALUES (:id, 'COMPRA', 1, :t, :f)"
        ),
        {"id": id_flujo, "t": ahora, "f": FIRMA},
    )
    pasos = (
        (None, "Nota de pedido", [_r("actuacion"), _r("pedido_confirmado")]),
        (of["intendencia"], "Da el OK", [_r("aprobacion", of["intendencia"])]),
        (of["hacienda"], "Pasa a Compras", [_r("actuacion")]),
        (of["compras"], "Presupuestos y cuadro comparativo", [_r("compra_adjudicada")]),
        (of["contaduria"], "Imputación preventiva", [_r("preventiva")]),
        (of["hacienda"], "Factibilidad financiera", [_r("factibilidad")]),
        (of["auditoria"], "Intervención preventiva", [_r("intervencion_preventiva")]),
        (of["legal"], "Dictamen", [_r("dictamen")]),
        (of["intendencia"], "Decreto", [_r("decreto")]),
        (of["suministro"], "Remito conformado", [_r("remito")]),
        (of["compras"], "Facturas", [_r("facturas")]),
        (of["contaduria"], "Compromiso y orden de pago", [_r("orden_pago")]),
        (of["auditoria"], "Intervención concomitante", [_r("intervencion_concomitante")]),
        (of["tesoreria"], "Pago y recibo, luego archivo", [_r("pagado")]),
    )
    for i, (oficina, tarea, requisitos) in enumerate(pasos, start=1):
        con.execute(
            sa.text(
                f"INSERT INTO {E}.flujo_paso (flujo_id, orden, oficina_codigo, tarea, requisitos) "
                "VALUES (:f, :o, :of, :t, CAST(:r AS jsonb))"
            ),
            {"f": id_flujo, "o": i, "of": oficina, "t": tarea, "r": json.dumps(requisitos)},
        )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {E}.tipo_tramite TO {ROL_APP};
                GRANT SELECT, INSERT ON {E}.flujo TO {ROL_APP};
                GRANT SELECT, INSERT ON {E}.flujo_paso TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # Las actuaciones de aprobación y devolución vuelven a ser actuaciones comunes y pases.
    op.execute(f"UPDATE {E}.actuacion SET tipo = 'nota' WHERE tipo = 'aprobacion'")
    op.execute(f"UPDATE {E}.actuacion SET tipo = 'pase' WHERE tipo = 'devolucion'")
    op.drop_constraint(op.f("ck_actuacion_tipo"), "actuacion", schema=E, type_="check")
    op.create_check_constraint(
        op.f("ck_actuacion_tipo"), "actuacion", f"tipo IN ({TIPOS_VIEJOS})", schema=E
    )
    op.drop_column("pase", "devolucion", schema=E)
    op.drop_column("pase", "paso_hacia", schema=E)
    op.drop_constraint(op.f("ck_expediente_flujo_completo"), "expediente", schema=E, type_="check")
    op.drop_constraint(
        op.f("fk_expediente_flujo_id_flujo"), "expediente", schema=E, type_="foreignkey"
    )
    op.drop_constraint(
        op.f("fk_expediente_tipo_codigo_tipo_tramite"), "expediente", schema=E, type_="foreignkey"
    )
    op.drop_column("expediente", "paso_actual", schema=E)
    op.drop_column("expediente", "flujo_id", schema=E)
    op.drop_column("expediente", "tipo_codigo", schema=E)
    op.drop_table("flujo_paso", schema=E)
    op.drop_table("flujo", schema=E)
    op.drop_table("tipo_tramite", schema=E)
