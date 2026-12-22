"""Respuestas de error uniformes.

El usuario recibe un mensaje comprensible en castellano y un identificador de pedido para reportar
el problema. El detalle técnico queda solo en el log, vinculado a ese identificador.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("municipal.errores")

MENSAJE_ERROR_INTERNO = (
    "No pudimos completar la operación. Intentá de nuevo en unos minutos; "
    "si el problema sigue, informá el código de error."
)

# Starlette responde en inglés cuando la ruta no existe o no admite el método.
MENSAJES_HTTP = {
    "Not Found": "No encontramos lo que buscás.",
    "Method Not Allowed": "Esta operación no está permitida.",
}

# Mensajes de validación por tipo de error de Pydantic (que los escribe en inglés).
MENSAJES_VALIDACION = {
    "missing": "Falta este dato.",
    "string_too_short": "Es demasiado corto (mínimo {min_length}).",
    "string_too_long": "Es demasiado largo (máximo {max_length}).",
    "string_pattern_mismatch": "No tiene el formato pedido.",
    "greater_than": "Tiene que ser mayor que {gt}.",
    "greater_than_equal": "Tiene que ser {ge} o más.",
    "less_than": "Tiene que ser menor que {lt}.",
    "less_than_equal": "Tiene que ser {le} o menos.",
    "extra_forbidden": "Este dato no se acepta.",
}


def detalle_validacion(error: Mapping[str, Any]) -> str:
    """El mensaje de un error de validación, en castellano."""
    tipo = str(error.get("type", ""))
    # Los validadores propios (`raise ValueError("...")`) ya escriben en castellano.
    if tipo == "value_error":
        return str(error.get("msg", "")).removeprefix("Value error, ")
    if tipo.startswith(("date", "time")):
        return "No es una fecha u hora válida."
    if tipo.startswith(("int", "float", "decimal")):
        return "No es un número válido."
    return MENSAJES_VALIDACION.get(tipo, "El valor no es válido.").format_map(
        error.get("ctx") or {}
    )


def id_pedido(request: Request) -> str:
    actual = getattr(request.state, "id_pedido", None)
    if isinstance(actual, str):
        return actual
    nuevo = uuid.uuid4().hex[:12]
    request.state.id_pedido = nuevo
    return nuevo


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        mensaje = exc.detail if isinstance(exc.detail, str) else "Solicitud no válida"
        mensaje = MENSAJES_HTTP.get(mensaje, mensaje)
        return JSONResponse(
            status_code=exc.status_code,
            content={"mensaje": mensaje, "codigo_error": id_pedido(request)},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validacion(request: Request, exc: RequestValidationError) -> JSONResponse:
        campos = [
            {
                "campo": ".".join(str(p) for p in e.get("loc", [])[1:]),
                "detalle": detalle_validacion(e),
            }
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "mensaje": "Revisá los datos ingresados.",
                "campos": campos,
                "codigo_error": id_pedido(request),
            },
        )

    @app.exception_handler(Exception)
    async def _interno(request: Request, exc: Exception) -> JSONResponse:
        codigo = id_pedido(request)
        logger.error(
            "Error no controlado en %s %s",
            request.method,
            request.url.path,
            exc_info=exc,
            extra={"id_pedido": codigo},
        )
        return JSONResponse(
            status_code=500,
            content={"mensaje": MENSAJE_ERROR_INTERNO, "codigo_error": codigo},
        )
