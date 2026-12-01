"""Respuestas de error uniformes.

El usuario recibe un mensaje comprensible en castellano y un identificador de pedido para reportar
el problema. El detalle técnico queda solo en el log, vinculado a ese identificador.
"""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("municipal.errores")

MENSAJE_ERROR_INTERNO = (
    "No pudimos completar la operación. Intentá de nuevo en unos minutos; "
    "si el problema sigue, informá el código de error."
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
        return JSONResponse(
            status_code=exc.status_code,
            content={"mensaje": mensaje, "codigo_error": id_pedido(request)},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validacion(request: Request, exc: RequestValidationError) -> JSONResponse:
        campos = [
            {"campo": ".".join(str(p) for p in e.get("loc", [])[1:]), "detalle": e.get("msg", "")}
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
