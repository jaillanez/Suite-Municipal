"""Texto normalizado para comparar y distancia entre dos puntos. Python puro.

La app del inspector normaliza igual sin señal (apps/web/src/lib/inspector/buscar.ts): si cambia
una regla acá, cambia allá.
"""

from __future__ import annotations

import math
import re

# La ñ cuenta como n: si se la saca, «Muñoz» queda en dos pedazos y no se encuentra.
_TILDES = str.maketrans("áéíóúüñ", "aeiouun")
_NO_ALNUM = re.compile(r"[^a-z0-9 ]+")
_ESPACIOS = re.compile(r"\s+")


def normalizar(texto: str) -> str:
    t = texto.strip().lower().translate(_TILDES)
    t = _NO_ALNUM.sub(" ", t)
    return _ESPACIOS.sub(" ", t).strip()


def distancia_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia haversine en metros."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
