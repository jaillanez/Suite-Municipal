"""CUIT/CUIL: normalización y control del dígito verificador.

El algoritmo es el público de ARCA (módulo 11 con los pesos 5, 4, 3, 2, 7, 6, 5, 4, 3, 2). Que el
número sea válido no significa que exista ni que esté activo: eso solo lo puede confirmar ARCA.
"""

from __future__ import annotations

from enum import StrEnum

_PESOS = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)

# Prefijos que asigna ARCA según el tipo de persona.
_PREFIJOS_HUMANA = frozenset({"20", "23", "24", "25", "26", "27"})
_PREFIJOS_JURIDICA = frozenset({"30", "33", "34"})


class CuitInvalido(ValueError):
    """El texto no es un CUIT con formato y dígito verificador correctos."""


class TipoPersona(StrEnum):
    HUMANA = "humana"
    JURIDICA = "juridica"


def digito_verificador(primeros_diez: str) -> int:
    suma = sum(int(c) * p for c, p in zip(primeros_diez, _PESOS, strict=True))
    resto = 11 - (suma % 11)
    if resto == 11:
        return 0
    if resto == 10:
        # ARCA no asigna CUIT cuyo verificador daría 10 con ese prefijo.
        return -1
    return resto


def normalizar_cuit(texto: str) -> str:
    """Devuelve los 11 dígitos del CUIT, sin guiones ni espacios, o lanza `CuitInvalido`."""
    limpio = "".join(c for c in texto if c not in " -.")
    if len(limpio) != 11 or not limpio.isdigit():
        raise CuitInvalido("El CUIT debe tener 11 números.")
    prefijo = limpio[:2]
    if prefijo not in _PREFIJOS_HUMANA | _PREFIJOS_JURIDICA:
        raise CuitInvalido("El CUIT no empieza con un prefijo válido.")
    if digito_verificador(limpio[:10]) != int(limpio[10]):
        raise CuitInvalido("El CUIT no es válido: revisá el último número.")
    return limpio


def tipo_persona(cuit: str) -> TipoPersona:
    """Tipo de persona según el prefijo de un CUIT ya normalizado."""
    return TipoPersona.JURIDICA if cuit[:2] in _PREFIJOS_JURIDICA else TipoPersona.HUMANA


def formatear_cuit(cuit: str) -> str:
    """`20123456786` → `20-12345678-6`."""
    return f"{cuit[:2]}-{cuit[2:10]}-{cuit[10]}"
