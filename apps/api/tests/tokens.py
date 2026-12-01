"""Emisión de tokens de prueba firmados con una clave RSA generada en la prueba."""

from __future__ import annotations

import time
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from municipal.config import Settings
from municipal.modules.identidad.infrastructure.verificador import VerificadorToken

CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTRA_CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def emitir(
    settings: Settings,
    roles: list[str] | None = None,
    clave: rsa.RSAPrivateKey = CLAVE,
    **cambios: Any,
) -> str:
    ahora = int(time.time())
    datos: dict[str, Any] = {
        "sub": "usuario-prueba-1",
        "iss": settings.oidc_issuer,
        "aud": [settings.oidc_audience, "account"],
        "iat": ahora,
        "exp": ahora + 300,
        "name": "Persona De Prueba",
        "email": "persona.prueba@rivadavia.test",
        "resource_access": {settings.oidc_cliente_roles: {"roles": roles or []}},
    }
    datos.update(cambios)
    return jwt.encode(datos, clave, algorithm="RS256")


def verificador_de_prueba(settings: Settings) -> VerificadorToken:
    return VerificadorToken(settings, obtener_clave=lambda _token: CLAVE.public_key())
