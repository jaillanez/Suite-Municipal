"""Saca los enlaces personales del registro de accesos: quien lee el log no puede usarlos."""

from __future__ import annotations

import logging
import re

_ENLACE = re.compile(r"(/publico/(?:[\w-]+/)+)[\w-]{40,}")


def ocultar_enlace(ruta: str) -> str:
    return _ENLACE.sub(r"\1***", ruta)


class FiltroEnlaces(logging.Filter):
    """uvicorn registra (cliente, método, ruta, versión, estado)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(ocultar_enlace(a) if isinstance(a, str) else a for a in record.args)
        return True


def proteger_registro() -> None:
    registro = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, FiltroEnlaces) for f in registro.filters):
        registro.addFilter(FiltroEnlaces())
