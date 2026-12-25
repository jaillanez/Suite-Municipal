"""Calles y cómo las escribe la gente.

El cardinal es un dato propio de la calle, nunca pegado al nombre: Cabot Este y Cabot Oeste están
a kilómetros una de otra. Los identificadores salen del contenido (uuid5), con los mismos espacios
de nombres que suite-tarjeta: una calle traída de allá y la misma cargada acá coinciden.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum

from municipal.modules.habilitaciones.domain.direcciones import (
    ESTE,
    NORTE,
    OESTE,
    SIN,
    SUR,
    analizar,
    clave_calle,
)

CARDINALES = (SIN, NORTE, SUR, ESTE, OESTE)
_NS_CALLE = uuid.UUID("b9a7c3d2-1e4f-5a6b-8c9d-0e1f2a3b4c5d")
_NS_VARIANTE = uuid.UUID("c8b6d4e3-2f5a-6b7c-9d0e-1f2a3b4c5d6e")


class Confianza(StrEnum):
    EXACTA = "EXACTA"
    VARIANTE = "VARIANTE"
    SIN_RESOLVER = "SIN_RESOLVER"


@dataclass(frozen=True, slots=True)
class DireccionResuelta:
    """Nunca es un error: lo que no se reconoce vuelve SIN_RESOLVER con el texto intacto."""

    calle_id: uuid.UUID | None
    calle: str
    cardinal: str
    numero: str | None
    confianza: Confianza
    texto: str


def nombre_normalizado(nombre: str) -> str:
    return analizar(nombre).nombre_normalizado


def tipo_via(nombre: str) -> str:
    return analizar(nombre).tipo_via


def id_de_calle(normalizado: str, cardinal: str) -> uuid.UUID:
    return uuid.uuid5(_NS_CALLE, clave_calle(normalizado, cardinal))


def id_de_variante(normalizada: str) -> uuid.UUID:
    return uuid.uuid5(_NS_VARIANTE, normalizada)


def etiqueta(nombre: str, cardinal: str) -> str:
    """Como se elige en los formularios: «Cabot (Este)»."""
    return nombre if cardinal in ("", SIN) else f"{nombre} ({cardinal.capitalize()})"
