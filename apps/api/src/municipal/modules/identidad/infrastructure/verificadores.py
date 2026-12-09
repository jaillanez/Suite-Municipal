"""Verificadores de DNI y contraseña: Riva+ (real) y usuarios de PRUEBA (desarrollo y demo)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from http_message_signatures import HTTPMessageSigner, HTTPSignatureKeyResolver, algorithms
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings
from municipal.modules.identidad.domain.ingreso import (
    IdentidadNoDisponible,
    IngresoLimitado,
    PersonaVerificada,
)
from municipal.modules.identidad.infrastructure.models import UsuarioPruebaModel

logger = logging.getLogger("municipal.identidad")

# --------------------------------------------------------------------------- claves de prueba
_N, _R, _P = 2**14, 8, 1


def hash_clave_prueba(clave: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(clave.encode(), salt=sal, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(sal).decode()}${base64.b64encode(h).decode()}"


def verificar_clave_prueba(guardado: str, clave: str) -> bool:
    try:
        nombre, n, r, p, sal, h = guardado.split("$")
        if nombre != "scrypt":
            return False
        calculado = hashlib.scrypt(
            clave.encode(),
            salt=base64.b64decode(sal),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(base64.b64decode(h)),
        )
    except ValueError, binascii.Error:
        return False
    return hmac.compare_digest(calculado, base64.b64decode(h))


# Hash fijo para gastar el mismo tiempo cuando el DNI de prueba no existe.
_HASH_VACIO = hash_clave_prueba(secrets.token_urlsafe(16))


class VerificadorPrueba:
    """Usuarios ficticios de la tabla identidad.usuario_prueba (DNI 99xxxxxx)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def verificar(self, dni: str, password: str) -> PersonaVerificada | None:
        fila = await self._session.get(UsuarioPruebaModel, dni)
        if fila is None:
            verificar_clave_prueba(_HASH_VACIO, password)
            return None
        if not verificar_clave_prueba(fila.clave_hash, password):
            return None
        return PersonaVerificada(
            id_externo=f"prueba:{fila.dni}",
            nombre=fila.nombre,
            apellido=fila.apellido,
            email=fila.email,
            email_verificado=True,
        )


async def existe_usuario_prueba(session: AsyncSession, dni: str) -> bool:
    return (
        await session.scalar(select(UsuarioPruebaModel.dni).where(UsuarioPruebaModel.dni == dni))
    ) is not None


# --------------------------------------------------------------------------- Riva+
ETIQUETA = "riva-integracion-v1"
COMPONENTES = ("@method", "@path", "authorization", "content-type", "content-digest")


class _Resolver(HTTPSignatureKeyResolver):
    def __init__(self, privada: Ed25519PrivateKey) -> None:
        self._privada = privada

    def resolve_private_key(self, key_id: str) -> Ed25519PrivateKey:
        return self._privada


def cargar_privada(valor: str) -> Ed25519PrivateKey:
    try:
        crudo = base64.b64decode(valor, validate=True)
    except ValueError, binascii.Error:
        raise ValueError("La clave privada de Riva+ debe estar en Base64.") from None
    if len(crudo) != 32:
        raise ValueError("La clave privada de Riva+ debe ser Ed25519 de 32 bytes.")
    return Ed25519PrivateKey.from_private_bytes(crudo)


def firmar(request: httpx.Request, privada: Ed25519PrivateKey, id_clave: str) -> None:
    """Firma RFC 9421 igual que el cliente de ejemplo de Riva+ (docs/ejemplos)."""
    ahora = datetime.now(UTC)
    HTTPMessageSigner(signature_algorithm=algorithms.ED25519, key_resolver=_Resolver(privada)).sign(
        request,
        key_id=id_clave,
        created=ahora,
        expires=ahora + timedelta(seconds=60),
        nonce=uuid.uuid4().hex,
        tag=ETIQUETA,
        covered_component_ids=COMPONENTES,
        body=request.content,
    )


class VerificadorRivaplus:
    """Pregunta a Riva+ si el DNI y la contraseña son correctos. Riva+ no abre una sesión."""

    def __init__(self, settings: Settings, transporte: httpx.AsyncBaseTransport | None = None):
        self._url = settings.rivaplus_url
        self._id_clave = settings.rivaplus_id_clave
        self._api_key = settings.rivaplus_api_key.get_secret_value()
        self._privada_b64 = settings.rivaplus_clave_privada.get_secret_value()
        self._timeout = settings.rivaplus_timeout_segundos
        self._transporte = transporte

    @property
    def configurado(self) -> bool:
        return bool(self._url and self._api_key and self._privada_b64)

    async def verificar(self, dni: str, password: str) -> PersonaVerificada | None:
        if not self.configurado:
            raise IdentidadNoDisponible("El ingreso con Riva+ no está configurado.")
        try:
            privada = cargar_privada(self._privada_b64)
        except ValueError as exc:
            logger.error("Configuración de Riva+ inválida: %s", exc)
            raise IdentidadNoDisponible(str(exc)) from None
        contenido = json.dumps({"dni": dni, "password": password}).encode()
        request = httpx.Request(
            "POST",
            self._url,
            headers={
                "Authorization": f"ApiKey {self._api_key}",
                "Content-Type": "application/json",
            },
            content=contenido,
        )
        firmar(request, privada, self._id_clave)
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, follow_redirects=False, transport=self._transporte
            ) as cliente:
                respuesta = await cliente.send(request)
        except httpx.HTTPError as exc:
            logger.warning("Riva+ no respondió: %s", type(exc).__name__)
            raise IdentidadNoDisponible("Riva+ no respondió.") from None
        if respuesta.status_code == 429:
            try:
                espera = int(respuesta.headers.get("retry-after", "60"))
            except ValueError:
                espera = 60
            raise IngresoLimitado(espera)
        if respuesta.status_code != 200:
            logger.warning("Riva+ respondió %s al verificar una credencial", respuesta.status_code)
            raise IdentidadNoDisponible("Riva+ respondió con error.")
        try:
            datos: dict[str, Any] = respuesta.json()
        except ValueError:
            raise IdentidadNoDisponible("Respuesta inválida de Riva+.") from None
        if datos.get("valido") is not True:
            return None
        persona = datos.get("persona")
        if not isinstance(persona, dict) or not persona.get("id"):
            raise IdentidadNoDisponible("Respuesta incompleta de Riva+.")
        return PersonaVerificada(
            id_externo=f"rivaplus:{persona['id']}",
            nombre=str(persona.get("nombre") or ""),
            apellido=str(persona.get("apellido") or ""),
            email=str(persona.get("email") or "").strip().lower(),
            email_verificado=persona.get("email_verificado") is True,
        )
