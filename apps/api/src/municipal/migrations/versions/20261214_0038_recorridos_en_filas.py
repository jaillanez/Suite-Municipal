"""Recorridos acomodados en filas y oficina Mesa de Entradas (14/12/2026).

La migración 0036 puso las cajas de los recorridos que ya existían en una sola fila, y con
muchos pasos (Compra tiene 16 cajas) se ven diminutas. Acá se acomodan en filas de cuatro, como
un texto: al terminar una fila la flecha baja y sigue al principio de la siguiente. Es el mismo
acomodo que el botón «Acomodar en filas» del lienzo (apps/web/.../flujos/acomodar.ts).

Solo se tocan los recorridos que siguen en una fila (todas las cajas con ``pos_y = 0``): los que
alguien ya acomodó a mano quedan como están. Solo cambian posiciones: ni pasos ni flechas.

Además se carga la oficina **Mesa de Entradas** (código y letra MESA), que no estaba entre las
oficinas iniciales (0007) y por eso no se podía elegir en un paso del recorrido. Si el municipio ya
cargó una oficina con ese nombre, no se agrega otra.

Revision ID: 0038_recorridos_en_filas
Revises: 0037_nota_con_formato
Create Date: 2026-12-14
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038_recorridos_en_filas"
down_revision: str | None = "0037_nota_con_formato"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

E = "expedientes"
POR_FILA = 4
CELDA_W, CELDA_H = 290, 190
TAMANO = {"inicio": (150, 68), "fin": (150, 68), "paso": (230, 104), "decision": (200, 136)}
ANCHO_0036 = 240


def _orden_de_lectura(con: sa.Connection, id_flujo: object) -> list[tuple[int, str]]:
    """Cajas desde el Inicio siguiendo las flechas; al final, las que no se alcanzan."""
    cajas = list(
        con.execute(
            sa.text(f"SELECT orden, clase FROM {E}.flujo_paso WHERE flujo_id = :f ORDER BY orden"),
            {"f": id_flujo},
        ).tuples()
    )
    flechas = list(
        con.execute(
            sa.text(
                f"SELECT desde, hacia FROM {E}.flujo_flecha WHERE flujo_id = :f "
                "ORDER BY desde, hacia"
            ),
            {"f": id_flujo},
        ).tuples()
    )
    clase = dict(cajas)
    orden: list[int] = []
    frente = [o for o, c in cajas if c == "inicio"] or [o for o, _ in cajas[:1]]
    while frente:
        siguiente: list[int] = []
        for o in frente:
            if o in orden:
                continue
            orden.append(o)
            siguiente += [h for d, h in flechas if d == o and h not in orden]
        frente = siguiente
    orden += [o for o, _ in cajas if o not in orden]
    return [(o, clase[o]) for o in orden]


def _mover(con: sa.Connection, id_flujo: object, o: int, x: int, y: int) -> None:
    con.execute(
        sa.text(
            f"UPDATE {E}.flujo_paso SET pos_x = :x, pos_y = :y WHERE flujo_id = :f AND orden = :o"
        ),
        {"f": id_flujo, "o": o, "x": x, "y": y},
    )


MARCA = "Migración 0038 (14/12/2026)"


def upgrade() -> None:
    con = op.get_bind()
    con.execute(
        sa.text(
            f"INSERT INTO {E}.oficina "
            "(codigo, nombre, activa, actualizado_en, actualizado_por, letra) "
            "SELECT 'MESA', 'Mesa de Entradas', true, now(), :marca, 'MESA' "
            f"WHERE NOT EXISTS (SELECT 1 FROM {E}.oficina "
            "WHERE codigo = 'MESA' OR lower(nombre) = 'mesa de entradas')"
        ),
        {"marca": MARCA},
    )
    en_fila = con.execute(
        sa.text(
            f"SELECT flujo_id FROM {E}.flujo_paso GROUP BY flujo_id "
            "HAVING bool_and(coalesce(pos_y, 0) = 0) AND count(*) > :n"
        ),
        {"n": POR_FILA},
    ).scalars()
    for id_flujo in list(en_fila):
        for i, (o, clase) in enumerate(_orden_de_lectura(con, id_flujo)):
            w, h = TAMANO.get(clase, TAMANO["paso"])
            x = (i % POR_FILA) * CELDA_W + (TAMANO["paso"][0] - w) // 2
            y = (i // POR_FILA) * CELDA_H + (TAMANO["decision"][1] - h) // 2
            _mover(con, id_flujo, o, x, y)


def downgrade() -> None:
    # La oficina se quita solo si la cargó esta migración y nadie la usó todavía.
    op.execute(
        f"""
        DELETE FROM {E}.oficina o WHERE o.codigo = 'MESA' AND o.actualizado_por = '{MARCA}'
        AND NOT EXISTS (SELECT 1 FROM {E}.flujo_paso WHERE oficina_codigo = 'MESA')
        AND NOT EXISTS (SELECT 1 FROM {E}.actuacion WHERE oficina_codigo = 'MESA')
        AND NOT EXISTS (SELECT 1 FROM {E}.pase
                        WHERE desde_oficina = 'MESA' OR hacia_oficina = 'MESA')
        AND NOT EXISTS (SELECT 1 FROM {E}.expediente
                        WHERE oficina_actual = 'MESA' OR oficina_iniciadora = 'MESA')
        AND NOT EXISTS (SELECT 1 FROM {E}.integrante WHERE oficina_codigo = 'MESA')
        """
    )
    # Vuelve a la fila única de la 0036 (solo para los recorridos que quedaron en filas de cuatro).
    con = op.get_bind()
    flujos = con.execute(sa.text(f"SELECT DISTINCT flujo_id FROM {E}.flujo_paso")).scalars()
    for id_flujo in list(flujos):
        cajas = _orden_de_lectura(con, id_flujo)
        if len(cajas) <= POR_FILA:
            continue
        for i, (o, _) in enumerate(cajas):
            _mover(con, id_flujo, o, i * ANCHO_0036, 0)
