"""Emisión de tokens de prueba con el mismo formato que emite el ingreso de 1908."""

from __future__ import annotations

import time
from typing import Any

import jwt

from municipal.config import Settings
from municipal.modules.identidad.infrastructure.verificador import (
    AUDIENCIA,
    EMISOR,
    VerificadorToken,
    secreto_de,
)

OTRA_CLAVE = "otro-secreto-que-no-es-el-de-1908-para-pruebas-xx"


def emitir(
    settings: Settings,
    roles: list[str] | None = None,
    clave: str | None = None,
    **cambios: Any,
) -> str:
    ahora = int(time.time())
    datos: dict[str, Any] = {
        "iss": EMISOR,
        "aud": AUDIENCIA,
        "typ": "acceso",
        "sub": "usuario-prueba-1",
        "iat": ahora,
        "exp": ahora + 300,
        "sesion_inicio": ahora,
        "name": "Persona De Prueba",
        "email": "persona.prueba@rivadavia.test",
        "roles": roles or [],
    }
    datos.update(cambios)
    return jwt.encode(datos, clave or secreto_de(settings), algorithm="HS256")


def verificador_de_prueba(settings: Settings) -> VerificadorToken:
    return VerificadorToken(settings)
