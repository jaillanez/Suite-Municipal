"""Recorridos dibujados en un lienzo (13/12/2026).

- ``flujo_paso.clase``: inicio, paso, decisión o fin. ``pos_x``/``pos_y``: dónde está la caja.
- ``flujo_flecha``: flechas entre cajas; las que salen de una decisión llevan su respuesta («Sí»).
- Los recorridos que ya existen (en fila) reciben un «Inicio», un «Fin» y flechas en el mismo
  orden, así se ven y funcionan igual. Los números de los pasos no cambian: los expedientes en
  trámite siguen en su paso.

Revision ID: 0036_recorridos_dibujados
Revises: 0035_asistente_lectura
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0036_recorridos_dibujados"
down_revision: str | None = "0035_asistente_lectura"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
ROL_APP = "municipal_app"
ANCHO = 240  # separación horizontal entre cajas al acomodar los recorridos en fila


def upgrade() -> None:
    op.add_column(
        "flujo_paso",
        sa.Column("clase", sa.String(10), nullable=False, server_default="paso"),
        schema=E,
    )
    op.add_column("flujo_paso", sa.Column("pos_x", sa.Integer(), nullable=True), schema=E)
    op.add_column("flujo_paso", sa.Column("pos_y", sa.Integer(), nullable=True), schema=E)
    op.create_check_constraint(
        op.f("ck_flujo_paso_clase"),
        "flujo_paso",
        "clase IN ('inicio', 'paso', 'decision', 'fin')",
        schema=E,
    )
    op.create_table(
        "flujo_flecha",
        sa.Column("flujo_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("desde", sa.Integer(), nullable=False),
        sa.Column("hacia", sa.Integer(), nullable=False),
        sa.Column("etiqueta", sa.String(40), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("flujo_id", "desde", "hacia", name=op.f("pk_flujo_flecha")),
        sa.ForeignKeyConstraint(
            ["flujo_id", "desde"],
            [f"{E}.flujo_paso.flujo_id", f"{E}.flujo_paso.orden"],
            name=op.f("fk_flujo_flecha_desde_flujo_paso"),
        ),
        sa.ForeignKeyConstraint(
            ["flujo_id", "hacia"],
            [f"{E}.flujo_paso.flujo_id", f"{E}.flujo_paso.orden"],
            name=op.f("fk_flujo_flecha_hacia_flujo_paso"),
        ),
        sa.CheckConstraint("desde <> hacia", name=op.f("ck_flujo_flecha_distintas")),
        schema=E,
    )

    con = op.get_bind()
    flujos = con.execute(sa.text(f"SELECT DISTINCT flujo_id FROM {E}.flujo_paso")).scalars()
    for id_flujo in list(flujos):
        ordenes = list(
            con.execute(
                sa.text(f"SELECT orden FROM {E}.flujo_paso WHERE flujo_id = :f ORDER BY orden"),
                {"f": id_flujo},
            ).scalars()
        )
        inicio, fin = max(ordenes) + 1, max(ordenes) + 2
        cajas = [(inicio, "inicio", "Inicio"), (fin, "fin", "Fin")]
        for o, clase, texto in cajas:
            con.execute(
                sa.text(
                    f"INSERT INTO {E}.flujo_paso "
                    "(flujo_id, orden, oficina_codigo, tarea, requisitos, clase) "
                    "VALUES (:f, :o, NULL, :t, CAST('[]' AS jsonb), :c)"
                ),
                {"f": id_flujo, "o": o, "t": texto, "c": clase},
            )
        fila = [inicio, *ordenes, fin]
        for i, o in enumerate(fila):
            con.execute(
                sa.text(
                    f"UPDATE {E}.flujo_paso SET pos_x = :x, pos_y = 0 "
                    "WHERE flujo_id = :f AND orden = :o"
                ),
                {"f": id_flujo, "o": o, "x": i * ANCHO},
            )
        for a, b in zip(fila, fila[1:], strict=False):
            con.execute(
                sa.text(
                    f"INSERT INTO {E}.flujo_flecha (flujo_id, desde, hacia) VALUES (:f, :a, :b)"
                ),
                {"f": id_flujo, "a": a, "b": b},
            )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT ON {E}.flujo_flecha TO {ROL_APP};
                GRANT UPDATE (pos_x, pos_y) ON {E}.flujo_paso TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # Vuelve a recorridos en fila: se pierden las decisiones, las flechas y las posiciones. Los
    # expedientes que estén en una caja que no es un paso quedan en su paso anterior más cercano.
    op.drop_table("flujo_flecha", schema=E)
    op.execute(
        f"""
        UPDATE {E}.expediente e SET paso_actual = (
            SELECT max(p.orden) FROM {E}.flujo_paso p
            WHERE p.flujo_id = e.flujo_id AND p.clase = 'paso'
        )
        WHERE e.flujo_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM {E}.flujo_paso p
            WHERE p.flujo_id = e.flujo_id AND p.orden = e.paso_actual AND p.clase = 'paso'
        )
        """
    )
    op.execute(
        f"""
        UPDATE {E}.pase SET paso_hacia = NULL
        WHERE paso_hacia IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM {E}.expediente e JOIN {E}.flujo_paso p ON p.flujo_id = e.flujo_id
            WHERE e.id = pase.expediente_id AND p.orden = pase.paso_hacia AND p.clase = 'paso'
        )
        """
    )
    op.execute(f"DELETE FROM {E}.flujo_paso WHERE clase <> 'paso'")
    op.drop_constraint(op.f("ck_flujo_paso_clase"), "flujo_paso", schema=E, type_="check")
    op.drop_column("flujo_paso", "pos_y", schema=E)
    op.drop_column("flujo_paso", "pos_x", schema=E)
    op.drop_column("flujo_paso", "clase", schema=E)
