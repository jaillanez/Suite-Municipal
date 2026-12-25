"""Datos de ejemplo de suite-tarjeta: cómo se reconocen y cómo se sacan de 1908.

Los carga ``scripts/sembrar_demo_pantallas.py`` de suite-tarjeta y los marca: las habilitaciones en
``observaciones`` y la ruta con un autor propio. El pase no los copia. El del 25/12/2026 los trajo
antes de que se conociera la marca; ``quitar`` borra solo esos.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter
from typing import Any

from municipal.pase.comun import ahora, tabla_y_clave

H = "habilitaciones"
MARCA = "demo-pantallas"
_NS = uuid.uuid5(uuid.NAMESPACE_DNS, "suite-tarjeta.demo-pantallas")
ACTOR = uuid.uuid5(_NS, "actor")
RUTA = uuid.uuid5(_NS, "ruta")


def _ids(destino: Any, sql: str, *valores: object) -> list[str]:
    return [str(f[0]) for f in destino.execute(sql, valores).fetchall()]


def quitar(destino: Any) -> dict[str, int]:
    """Borra las habilitaciones y la ruta de ejemplo que trajo el pase, con lo que cuelga de ellas.

    Solo borra filas anotadas en el registro del pase. Si alguien cargó algo encima en 1908, la
    base lo rechaza y no se borra nada. No borra el historial de auditoría.
    """
    habs = _ids(
        destino,
        f"SELECT h.id FROM {H}.habilitacion h JOIN pase.registro r ON r.id_destino = h.id::text "  # noqa: S608
        f"AND r.tabla = '{H}.habilitacion' WHERE h.observaciones = %s",
        MARCA,
    )
    sols = _ids(
        destino,
        f"SELECT h.solicitud_id FROM {H}.habilitacion h JOIN pase.registro r "  # noqa: S608
        f"ON r.id_destino = h.solicitud_id::text AND r.tabla = '{H}.solicitud' "
        "WHERE h.id = ANY(%s::uuid[]) AND r.id_origen LIKE 'reemplazo:%%'",
        habs,
    )
    rutas = [str(RUTA)]
    paradas = _ids(destino, f"SELECT id FROM {H}.parada WHERE ruta_id = ANY(%s::uuid[])", rutas)  # noqa: S608
    derivaciones = _ids(
        destino,
        f"SELECT DISTINCT derivacion_id FROM {H}.parada p WHERE id = ANY(%s::uuid[]) "  # noqa: S608
        f"AND derivacion_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM {H}.parada o "
        "WHERE o.derivacion_id = p.derivacion_id AND NOT o.id = ANY(%s::uuid[]))",
        paradas,
        paradas,
    )
    vinculados = destino.execute(
        "SELECT count(*) AS n FROM rentas.comercio WHERE solicitud_id = ANY(%s::uuid[])", (sols,)
    ).fetchone()
    if vinculados.n:
        raise SystemExit("Rentas ya vinculó una solicitud de ejemplo a un comercio: revisar antes.")

    borradas: Counter[str] = Counter()
    for tabla, columna, ids in (
        ("parada", "id", paradas),
        ("derivacion", "id", derivaciones),
        ("ruta", "id", rutas),
        ("habilitacion_historial", "habilitacion_id", habs),
        ("habilitacion", "id", habs),
        ("solicitud_historial", "solicitud_id", sols),
        ("solicitud", "id", sols),
    ):
        nombre = f"{H}.{tabla}"
        tabla_y_clave(nombre)
        filas = destino.execute(
            f"DELETE FROM {nombre} t USING pase.registro r WHERE r.tabla = %s "  # noqa: S608
            f"AND r.id_destino = t.id::text AND t.{columna} = ANY(%s::uuid[]) RETURNING t.id",
            (nombre, ids),
        ).fetchall()
        destino.execute(
            "DELETE FROM pase.registro WHERE tabla = %s AND id_destino = ANY(%s)",
            (nombre, [str(f[0]) for f in filas]),
        )
        borradas[tabla] = len(filas)
    if any(borradas.values()):
        destino.execute(
            "INSERT INTO auditoria.evento (id, ocurrido_en, actor_id, accion, entidad, "
            "entidad_id, datos) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                uuid.uuid7(),
                ahora(),
                "pase-suite-tarjeta",
                "pase.ejemplos_quitados",
                "pase.habilitaciones",
                MARCA,
                json.dumps({"borradas": dict(borradas)}),
            ),
        )
    return dict(borradas)
