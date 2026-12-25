"""Validación de los access tokens emitidos por el proveedor de identidad."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import jwt
from jwt import PyJWKClient

from municipal.config import Settings
from municipal.modules.identidad.domain.actor import Actor, Cuenta, roles_conocidos

logger = logging.getLogger("municipal.identidad")

ObtenerClave = Callable[[str], Any]


class TokenInvalido(Exception):
    """El token no es válido, venció o no corresponde a esta API."""


class VerificadorToken:
    def __init__(self, settings: Settings, obtener_clave: ObtenerClave | None = None) -> None:
        self._issuer = settings.oidc_issuer
        self._audience = settings.oidc_audience
        self._cliente = settings.oidc_cliente_roles
        if obtener_clave is None:
            cliente_jwks = PyJWKClient(settings.jwks_url, cache_keys=True, lifespan=600)

            def obtener_clave(token: str) -> Any:
                return cliente_jwks.get_signing_key_from_jwt(token).key

        self._obtener_clave = obtener_clave

    def verificar(self, token: str) -> Actor:
        datos = self._datos(token)
        roles = datos.get("resource_access", {}).get(self._cliente, {}).get("roles", [])
        nombre = datos.get("name") or datos.get("preferred_username") or ""
        return Actor(
            id=str(datos["sub"]),
            nombre=str(nombre),
            email=str(datos.get("email", "")),
            roles=roles_conocidos(roles if isinstance(roles, list) else []),
            email_verificado=datos.get("email_verified") is True,
        )

    def _datos(self, token: str) -> dict[str, Any]:
        try:
            clave = self._obtener_clave(token)
            datos: dict[str, Any] = jwt.decode(
                token,
                clave,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                leeway=30,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
        except jwt.PyJWTError as exc:
            # Sin el token en el log: solo el tipo de error.
            logger.info("Token rechazado: %s", type(exc).__name__)
            raise TokenInvalido from exc
        return datos


class VerificadorCuenta(VerificadorToken):
    """Los tokens del portal del comercio: otro emisor y otra audiencia. Uno del municipio no sirve
    acá, ni uno de acá en el resto del sistema."""

    def __init__(self, settings: Settings, obtener_clave: ObtenerClave | None = None) -> None:
        super().__init__(
            settings.model_copy(
                update={
                    "oidc_issuer": settings.comercio_oidc_issuer,
                    "oidc_audience": settings.comercio_oidc_audience,
                    "oidc_jwks_url": settings.comercio_oidc_jwks_url,
                }
            ),
            obtener_clave,
        )

    def cuenta(self, token: str) -> Cuenta:
        datos = self._datos(token)
        correo = str(datos.get("email", "")).strip().lower()
        if not correo or datos.get("email_verified") is not True:
            raise TokenInvalido("correo sin confirmar")
        return Cuenta(str(datos["sub"]), str(datos.get("name") or correo), correo)
