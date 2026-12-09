"""Lo que se quita del texto antes de mandarlo al servicio de IA (Ley 25.326: minimización).

Se reemplazan por una marca los datos que identifican a personas y no hacen falta para redactar:
CUIL o CUIT de personas (prefijos 20, 23, 24 y 27; con guiones o después de «CUIL»/«CUIT»),
DNI escritos con su sigla, correos, teléfonos escritos con su palabra y CBU o CVU (22 dígitos).
Los CUIT de empresas (30, 33 y 34) se dejan: identifican a los proveedores del expediente.

Limitación conocida: un domicilio o un nombre propio escrito libremente no se puede detectar con
seguridad; por eso tampoco se mandan los nombres de quienes firmaron las actuaciones.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re

_REGLAS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b\d{22}\b"), "[CBU OCULTO]"),
    # Con guiones, o sin guiones solo después de «CUIL» o «CUIT»: once dígitos sueltos pueden ser
    # una partida presupuestaria (por ejemplo 20102010232) y esos no se tocan.
    (re.compile(r"\b(?:20|23|24|27)-\d{8}-\d\b"), "[CUIL OCULTO]"),
    (
        re.compile(
            r"\b(?:CUIL|CUIT)(?:\s*(?:n\.?\s?[º°o]\.?|nro\.?|:))?\s*(?:20|23|24|27)\d{9}\b", re.I
        ),
        "[CUIL OCULTO]",
    ),
    (
        re.compile(
            r"\b(?:D\.?\s?N\.?\s?I\.?|documento)(?:\s*(?:n\.?\s?[º°o]\.?|nro\.?|:))?\s*"
            r"\d{1,2}\.?\d{3}\.?\d{3}\b",
            re.IGNORECASE,
        ),
        "[DNI OCULTO]",
    ),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[CORREO OCULTO]"),
    (
        re.compile(
            r"\b(?:tel(?:éfono|efono)?|cel(?:ular)?|whatsapp)\.?:?\s*[\d\s()+-]{6,}\d",
            re.IGNORECASE,
        ),
        "[TELÉFONO OCULTO]",
    ),
)


def ocultar_datos(texto: str) -> tuple[str, int]:
    """Devuelve el texto con los datos personales reemplazados y cuántos se ocultaron."""
    total = 0
    for patron, marca in _REGLAS:
        texto, n = patron.subn(marca, texto)
        total += n
    return texto, total
