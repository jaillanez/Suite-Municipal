"""Tablas de configuración de Flota: sedes, áreas y tipos de unidad (traídas de suite-tarjeta).

Son datos, no código: el municipio las da de alta, las corrige y las da de baja desde
Flota → Configuración. La unidad guarda el NOMBRE de la sede y del área (lo que se lee en el
padrón y en las planillas) y el CÓDIGO del tipo (estable: lo usa el código interno).

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum

from municipal.modules.flota.domain.reglas import FlotaInvalida


class ClaseCatalogo(StrEnum):
    SEDE = "SEDE"
    AREA = "AREA"
    TIPO = "TIPO"


# Largo de la sigla que entra en el código interno FL-<SEDE>-<TIPO>-NNN. El área no tiene sigla.
LARGO_SIGLA: dict[ClaseCatalogo, int] = {ClaseCatalogo.SEDE: 3, ClaseCatalogo.TIPO: 2}

# Tipos de fábrica (los mismos de suite-tarjeta; el resto los agrega el municipio). OTRO es el
# «sin clasificar» y LIVIANO el tipo por defecto: estos dos no se pueden borrar ni desactivar.
TIPOS_BASE: tuple[tuple[str, str, str], ...] = (
    ("LIVIANO", "Liviano", "LV"),
    ("CAMION", "Camión", "CA"),
    ("MOTO", "Moto", "MO"),
    ("BUS", "Colectivo", "BU"),
    ("MAQUINARIA", "Maquinaria", "MQ"),
    ("ACOPLADO", "Acoplado", "AC"),
    ("OTRO", "Otro", "OT"),
)
TIPOS_PROTEGIDOS = frozenset({"OTRO", "LIVIANO"})


def sin_tildes(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()


def normalizar_nombre(nombre: str) -> str:
    limpio = " ".join((nombre or "").split())
    if not limpio:
        raise FlotaInvalida("El nombre no puede quedar vacío.")
    if len(limpio) > 120:
        raise FlotaInvalida("El nombre es demasiado largo (máximo 120 caracteres).")
    return limpio


def codigo_desde_nombre(nombre: str) -> str:
    """Clave en mayúsculas sin tildes ni espacios: «Camión regador» → «CAMION_REGADOR»."""
    base = re.sub(r"[^A-Z0-9]+", "_", sin_tildes(nombre).upper()).strip("_")
    if not base:
        raise FlotaInvalida("El nombre tiene que tener al menos una letra o un número.")
    return base[:20]


def mismo_nombre(a: str, b: str) -> bool:
    """Comparación tolerante (mayúsculas, tildes y espacios) para no duplicar «Corralón»."""
    try:
        return codigo_desde_nombre(a) == codigo_desde_nombre(b)
    except FlotaInvalida:
        return False


def sigla_sugerida(clase: ClaseCatalogo, nombre: str) -> str:
    largo = LARGO_SIGLA.get(clase, 0)
    if not largo:
        return ""
    letras = "".join(c for c in sin_tildes(nombre).upper() if c.isalpha())
    vacia = "GEN" if clase is ClaseCatalogo.SEDE else "OT"
    return (letras[:largo] or vacia).ljust(largo, "X")


def sigla_libre(clase: ClaseCatalogo, nombre: str, usadas: set[str]) -> str:
    """Sigla automática que no repite una ya usada: primero las letras del principio («COR»),
    después las iniciales de cada palabra («Corralón Sur» → «CSU»), después con un número."""
    sugerida = sigla_sugerida(clase, nombre)
    largo = LARGO_SIGLA.get(clase, 0)
    if not largo or sugerida not in usadas:
        return sugerida
    palabras = ["".join(c for c in p if c.isalpha()) for p in sin_tildes(nombre).upper().split()]
    palabras = [p for p in palabras if p]
    candidatas: list[str] = []
    if len(palabras) > 1:
        candidatas.append("".join(p[0] for p in palabras)[:largo])
        candidatas.append((palabras[0][0] + palabras[-1])[:largo])
    candidatas += [sugerida[: largo - 1] + str(n) for n in range(2, 10)]
    for c in candidatas:
        if len(c) == largo and c not in usadas:
            return c
    return sugerida  # pragma: no cover - 10 colisiones seguidas: que la elija la persona


def validar_sigla(clase: ClaseCatalogo, sigla: str) -> str:
    largo = LARGO_SIGLA.get(clase, 0)
    if not largo:
        return ""
    s = (sigla or "").strip().upper()
    if not re.fullmatch(rf"[A-Z0-9]{{{largo}}}", s):
        raise FlotaInvalida(
            f"La sigla tiene que ser de {largo} letras o números (por ejemplo, «{'COR'[:largo]}»)."
        )
    return s
