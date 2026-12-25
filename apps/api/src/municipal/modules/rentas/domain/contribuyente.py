"""Quién es quién: documentos y nombres de personas y empresas.

Solo el DNI o el CUIT dice que dos registros son de la misma persona. Un nombre igual es apenas una
pista: la confirma alguien de Rentas. Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
import unicodedata

from municipal.modules.rentas.domain.liquidacion import dni_de, validar_documento


def clave(documento: str) -> str:
    """Lo que identifica a la persona: su DNI, también si se escribió el CUIT; o el CUIT de la
    empresa."""
    limpio = validar_documento(documento)
    return dni_de(limpio) or limpio


def es_empresa(clave_: str) -> bool:
    return len(clave_) == 11


def palabras(nombre: str) -> frozenset[str]:
    """Las palabras del nombre, sin tildes ni signos; la Ñ se conserva."""
    texto = nombre.upper().replace("Ñ", "\0")
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)
    ).replace("\0", "Ñ")
    return frozenset(re.findall(r"[A-ZÑ0-9]{2,}", texto))


def se_parecen(uno: str, otro: str) -> bool:
    """Todas las palabras de un nombre están en el otro, y son al menos dos (apellido y nombre)."""
    a, b = palabras(uno), palabras(otro)
    return min(len(a), len(b)) >= 2 and (a <= b or b <= a)
