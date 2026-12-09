"""Tokens de sesión propios de 1908: se emiten al ingresar y se validan en cada pedido.

Dos tipos, firmados con MUNICIPAL_SESION_SECRETO (HS256):
- "acceso": corto (15 min), lleva nombre, correo y roles. La API lo valida en cada pedido.
- "renovacion": dura hasta el máximo de la sesión (10 h). Solo sirve para pedir un acceso nuevo;
  al renovar se releen los roles y si el usuario sigue activo, así un cambio de roles o una baja
  rige en minutos.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import jwt

from municipal.config import Settings
from municipal.modules.identidad.domain.actor import Actor, roles_conocidos

logger = logging.getLogger("municipal.identidad")

EMISOR = "1908"
AUDIENCIA = "1908-api"
SECRETO_DESARROLLO = Settings.model_fields["sesion_secreto"].default.get_secret_value()


class TokenInvalido(Exception):
    """El token no es válido, venció o no corresponde a esta API."""


def secreto_de(settings: Settings) -> str:
    valor = settings.sesion_secreto.get_secret_value()
    if len(valor) < 32:
        raise RuntimeError("MUNICIPAL_SESION_SECRETO debe tener al menos 32 caracteres")
    if settings.environment in ("staging", "prod") and valor == SECRETO_DESARROLLO:
        raise RuntimeError("MUNICIPAL_SESION_SECRETO no puede ser el de desarrollo")
    return valor


def emitir_acceso(
    settings: Settings,
    *,
    usuario_id: str,
    nombre: str,
    email: str,
    email_verificado: bool,
    roles: list[str],
    sesion_inicio: int,
) -> tuple[str, int]:
    """Devuelve el token y su vencimiento (segundos desde epoch). Nunca pasa el máximo."""
    ahora = int(time.time())
    vence = min(
        ahora + settings.sesion_minutos_token * 60,
        sesion_inicio + settings.sesion_horas_maximo * 3600,
    )
    datos = {
        "iss": EMISOR,
        "aud": AUDIENCIA,
        "typ": "acceso",
        "sub": usuario_id,
        "iat": ahora,
        "exp": vence,
        "name": nombre,
        "email": email,
        "email_verified": email_verificado,
        "roles": roles,
        "sesion_inicio": sesion_inicio,
    }
    return jwt.encode(datos, secreto_de(settings), algorithm="HS256"), vence


def emitir_renovacion(settings: Settings, *, usuario_id: str, sesion_inicio: int) -> str:
    datos = {
        "iss": EMISOR,
        "aud": AUDIENCIA,
        "typ": "renovacion",
        "sub": usuario_id,
        "iat": int(time.time()),
        "exp": sesion_inicio + settings.sesion_horas_maximo * 3600,
        "sesion_inicio": sesion_inicio,
    }
    return jwt.encode(datos, secreto_de(settings), algorithm="HS256")


def decodificar(settings: Settings, token: str, tipo: str) -> dict[str, Any]:
    try:
        datos: dict[str, Any] = jwt.decode(
            token,
            secreto_de(settings),
            algorithms=["HS256"],
            audience=AUDIENCIA,
            issuer=EMISOR,
            leeway=10,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        # Sin el token en el log: solo el tipo de error.
        logger.info("Token rechazado: %s", type(exc).__name__)
        raise TokenInvalido from exc
    if datos.get("typ") != tipo or not isinstance(datos.get("sesion_inicio"), int):
        raise TokenInvalido
    return datos


class VerificadorToken:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def verificar(self, token: str) -> Actor:
        datos = decodificar(self._settings, token, "acceso")
        roles = datos.get("roles", [])
        return Actor(
            id=str(datos["sub"]),
            nombre=str(datos.get("name") or ""),
            email=str(datos.get("email", "")),
            roles=roles_conocidos(roles if isinstance(roles, list) else []),
            email_verificado=datos.get("email_verified") is True,
        )
