"""Rutas de inspección: en qué orden se recorren las paradas y qué se puede marcar.

Muchos comercios del padrón no tienen coordenadas; lo que hay es calle y número. No se inventan
coordenadas: se ordena con lo disponible.

1. Se agrupa por calle y cardinal (Cabot Este y Cabot Oeste son recorridos distintos).
2. Dentro de cada calle, por número de puerta; sin número, al final.
3. Se encadenan las calles por cercanía, arrancando de la que está más al oeste. La posición de una
   calle es el promedio de sus paradas con coordenadas o, si no hay, el punto de la calle.
4. Las paradas sin calle conocida van al final: el inspector las tiene que buscar.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from municipal.modules.habilitaciones.domain.texto import distancia_m


class EstadoRuta(StrEnum):
    PLANIFICADA = "planificada"
    EN_CURSO = "en_curso"
    CERRADA = "cerrada"


class ResultadoParada(StrEnum):
    VISITADA = "visitada"
    NO_ESTABA = "no_estaba"
    CERRADO = "cerrado"
    NO_CORRESPONDE = "no_corresponde"
    NO_UBICADA = "no_ubicada"


ETIQUETA_RUTA = {
    EstadoRuta.PLANIFICADA: "Planificada",
    EstadoRuta.EN_CURSO: "En curso",
    EstadoRuta.CERRADA: "Cerrada",
}
ETIQUETA_RESULTADO = {
    ResultadoParada.VISITADA: "Visitada",
    ResultadoParada.NO_ESTABA: "No estaba",
    ResultadoParada.CERRADO: "Cerrado",
    ResultadoParada.NO_CORRESPONDE: "No corresponde",
    ResultadoParada.NO_UBICADA: "No se ubicó",
}

Punto = tuple[float, float]
Clave = tuple[str, str]


@dataclass(frozen=True, slots=True)
class ParadaOrden:
    id: str
    calle: str  # nombre normalizado; vacío si no se reconoció
    numero: int | None
    cardinal: str
    lat: float | None
    lon: float | None


def precision(p: ParadaOrden) -> str:
    """Qué tan bien está ubicada la parada: el inspector lo ve."""
    if p.lat is not None and p.lon is not None:
        return "coordenada"
    return "calle" if p.calle else "sin_resolver"


def _centro(grupo: Sequence[ParadaOrden], puntos: Mapping[Clave, Punto]) -> Punto | None:
    coords = [(p.lat, p.lon) for p in grupo if p.lat is not None and p.lon is not None]
    if coords:
        return (sum(c[0] for c in coords) / len(coords), sum(c[1] for c in coords) / len(coords))
    return puntos.get((grupo[0].calle, grupo[0].cardinal))


def ordenar_paradas(
    paradas: Sequence[ParadaOrden], puntos: Mapping[Clave, Punto]
) -> list[ParadaOrden]:
    """Las paradas en el orden de recorrido. Con los mismos datos da siempre lo mismo."""
    grupos: dict[Clave, list[ParadaOrden]] = {}
    for p in paradas:
        if p.calle:
            grupos.setdefault((p.calle, p.cardinal), []).append(p)
    for g in grupos.values():
        g.sort(key=lambda p: (p.numero is None, p.numero or 0, p.id))

    con_centro: list[tuple[Clave, list[ParadaOrden], Punto]] = []
    sin_centro: list[tuple[Clave, list[ParadaOrden]]] = []
    for clave, g in grupos.items():
        centro = _centro(g, puntos)
        if centro is None:
            sin_centro.append((clave, g))
        else:
            con_centro.append((clave, g, centro))

    orden: list[ParadaOrden] = []
    if con_centro:
        actual = min(con_centro, key=lambda it: (it[2][1], it[2][0], it[0]))
        while True:
            con_centro.remove(actual)
            orden.extend(actual[1])
            if not con_centro:
                break
            lat, lon = actual[2]
            actual = min(con_centro, key=lambda it: (distancia_m(lat, lon, *it[2]), it[0]))
    for _, g in sorted(sin_centro, key=lambda it: it[0]):
        orden.extend(g)
    orden.extend(sorted((p for p in paradas if not p.calle), key=lambda p: p.id))
    return orden


def distancia_a_tramo_m(punto: Punto, inicio: Punto, fin: Punto) -> float:
    """Distancia de un punto al segmento inicio-fin, en metros (alcanza para el departamento)."""
    escala_y = 111_320.0
    escala_x = escala_y * math.cos(math.radians((inicio[0] + fin[0] + punto[0]) / 3))
    bx, by = (fin[1] - inicio[1]) * escala_x, (fin[0] - inicio[0]) * escala_y
    px, py = (punto[1] - inicio[1]) * escala_x, (punto[0] - inicio[0]) * escala_y
    largo2 = bx * bx + by * by
    t = max(0.0, min(1.0, (px * bx + py * by) / largo2)) if largo2 else 0.0
    return math.hypot(px - t * bx, py - t * by)
