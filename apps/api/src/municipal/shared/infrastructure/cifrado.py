"""Cifrado de secretos guardados en la base (contraseñas que se cargan desde la aplicación).

Usa Fernet (AES-128 en modo CBC con HMAC-SHA256, de la librería `cryptography`, que ya era
dependencia). La clave sale de ``MUNICIPAL_CIFRADO_CLAVE`` y nunca se guarda en la base ni en el
código. Lo cifrado no se puede leer sin esa clave; si la clave cambia, hay que volver a cargar
los secretos.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from municipal.config import get_settings


class SinClaveDeCifrado(RuntimeError):
    """Falta (o no sirve) la clave de cifrado del servidor. El mensaje es para el usuario."""


def _fernet() -> Fernet:
    clave = get_settings().cifrado_clave.get_secret_value().strip()
    if not clave:
        raise SinClaveDeCifrado(
            "El servidor no tiene configurada la clave de cifrado (MUNICIPAL_CIFRADO_CLAVE): "
            "pedile al administrador del sistema que la cargue."
        )
    try:
        return Fernet(clave.encode())
    except (ValueError, TypeError) as exc:
        raise SinClaveDeCifrado(
            "La clave de cifrado del servidor no es válida: pedile al administrador que la revise."
        ) from exc


def hay_clave() -> bool:
    try:
        _fernet()
    except SinClaveDeCifrado:
        return False
    return True


def cifrar(texto: str) -> str:
    return _fernet().encrypt(texto.encode("utf-8")).decode("ascii")


def descifrar(cifrado: str) -> str:
    try:
        return _fernet().decrypt(cifrado.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise SinClaveDeCifrado(
            "La contraseña guardada no se puede leer con la clave de cifrado actual: volvé a "
            "cargarla en Configuración."
        ) from exc
