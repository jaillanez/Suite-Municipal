"""Lectura del texto de los PDF adjuntos para el asistente (etapa D).

Solo se saca el texto que el PDF ya trae. Un PDF escaneado (una foto de papel) no tiene texto:
no se hace reconocimiento de caracteres, se avisa. Las fotos (JPG, PNG) no se leen.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from pypdf import PdfReader

HOJAS_MAXIMAS = 30
CARACTERES_POR_ARCHIVO = 4000


@dataclass(frozen=True, slots=True)
class TextoArchivo:
    nombre: str
    texto: str  # vacío si no se pudo leer
    aviso: str  # por qué no hay texto, o vacío


def leer_pdf(nombre: str, contenido: bytes) -> TextoArchivo:
    try:
        lector = PdfReader(io.BytesIO(contenido))
        if lector.is_encrypted:
            return TextoArchivo(nombre, "", "está protegido con clave")
        partes: list[str] = []
        largo = 0
        for hoja in lector.pages[:HOJAS_MAXIMAS]:
            t = " ".join((hoja.extract_text() or "").split())
            if t:
                partes.append(t)
                largo += len(t)
            if largo >= CARACTERES_POR_ARCHIVO:
                break
    except Exception:  # noqa: BLE001 - un PDF dañado no debe impedir el pedido
        return TextoArchivo(nombre, "", "no se pudo leer (está dañado)")
    texto = " ".join(partes)[:CARACTERES_POR_ARCHIVO]
    if not texto:
        return TextoArchivo(nombre, "", "no tiene texto (parece escaneado)")
    return TextoArchivo(nombre, texto, "")
