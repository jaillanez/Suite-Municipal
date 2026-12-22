"""Logs en JSON con redacción de datos sensibles.

Ningún log puede contener contraseñas, tokens, CUIT/CUIL, DNI ni CBU en claro. La redacción por
patrón es una red de seguridad: la regla primaria es no loguear esos datos.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

from municipal.shared.infrastructure.registro_accesos import ocultar_enlace

_BEARER_RE = re.compile(r"(?i)(\bbearer\s+)\S+")
_SECRETO_RE = re.compile(
    r'(?i)("?(?:password|contraseña|token|secret|client_secret)"?\s*[:=]\s*)("[^"]*"|\S+)'
)
# CBU/CVU: 22 dígitos. Se redacta antes que CUIT y DNI para no dejar fragmentos.
_CBU_RE = re.compile(r"\b\d{22}\b")
_CUIT_RE = re.compile(r"\b\d{2}-?\d{8}-?\d\b")
_DNI_RE = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}\b")


def redactar(texto: str) -> str:
    texto = ocultar_enlace(texto)
    texto = _BEARER_RE.sub(r"\1[REDACTADO]", texto)
    texto = _SECRETO_RE.sub(r"\1[REDACTADO]", texto)
    texto = _CBU_RE.sub("[CBU_REDACTADO]", texto)
    texto = _CUIT_RE.sub("[CUIT_REDACTADO]", texto)
    texto = _DNI_RE.sub("[DNI_REDACTADO]", texto)
    return texto


class FormatoJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        datos: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": redactar(record.getMessage()),
        }
        id_pedido = getattr(record, "id_pedido", None)
        if id_pedido:
            datos["id_pedido"] = id_pedido
        if record.exc_info:
            datos["excepcion"] = redactar(self.formatException(record.exc_info))
        return json.dumps(datos, ensure_ascii=False)


def configurar_logging(debug: bool = False) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(FormatoJson())
    raiz = logging.getLogger()
    raiz.handlers = [handler]
    raiz.setLevel(logging.DEBUG if debug else logging.INFO)
