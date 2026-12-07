"""Texto de un PDF, respetando las columnas, con `pypdf` (biblioteca en Python puro).

Límites para no quedar colgados con un archivo raro: tamaño, cantidad de hojas y tiempo de pypdf
acotado por sus propias protecciones (desde la 6.21.4 corrige los bucles y consumos de memoria
publicados). Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import io
import logging

from pypdf import PdfReader
from pypdf.errors import PdfReadError, PyPdfError

from municipal.modules.bancos.domain.reglas import BancoInvalido

TAMANO_MAXIMO = 20 * 1024 * 1024
HOJAS_MAXIMAS = 400

log = logging.getLogger(__name__)
# pypdf avisa por el log detalles del archivo que no hacen falta (y pueden traer datos).
logging.getLogger("pypdf").setLevel(logging.ERROR)


def es_pdf(datos: bytes) -> bool:
    return datos[:5] == b"%PDF-"


def texto_pdf(datos: bytes, *, columnas: bool = True) -> str:
    """Con `columnas`, el texto respeta la posición de cada columna (resumen del Banco San Juan).
    Sin `columnas`, el texto plano: algunos PDF (el resumen del BBVA) no se pueden sacar por
    columnas y sí así."""
    if not es_pdf(datos):
        raise BancoInvalido("El archivo no es un PDF.")
    if len(datos) > TAMANO_MAXIMO:
        raise BancoInvalido("El PDF es demasiado grande (más de 20 MB).")
    try:
        lector = PdfReader(io.BytesIO(datos))
        if lector.is_encrypted:
            raise BancoInvalido("El PDF tiene contraseña: subí uno sin contraseña.")
        if len(lector.pages) > HOJAS_MAXIMAS:
            raise BancoInvalido(f"El PDF tiene más de {HOJAS_MAXIMAS} hojas.")
        if columnas:
            return "\n".join(h.extract_text(extraction_mode="layout") for h in lector.pages)
        return "\n".join(h.extract_text(extraction_mode="plain") for h in lector.pages)
    except BancoInvalido:
        raise
    except (PdfReadError, PyPdfError, ValueError, KeyError, TypeError) as exc:
        log.warning("No se pudo leer un PDF: %s", type(exc).__name__)
        raise BancoInvalido(
            "No se pudo leer el PDF. Probá descargarlo de nuevo del banco."
        ) from exc
