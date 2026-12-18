"""Acceso de solo lectura a un buzón IMAP (biblioteca estándar `imaplib`, sin dependencias).

Trae los correos con ``BODY.PEEK[]``: no los marca como leídos, no los mueve ni los borra. Las
funciones son bloqueantes: se llaman desde un hilo (``asyncio.to_thread``).
"""

from __future__ import annotations

import contextlib
import imaplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

_MESES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class ErrorDeCorreo(RuntimeError):
    """No se pudo entrar o leer el buzón. El mensaje es para el usuario (sin la contraseña)."""


@dataclass(frozen=True, slots=True)
class DatosBuzon:
    servidor: str
    puerto: int
    usuario: str
    clave: str
    timeout: float


class Buzon(Protocol):
    def elegir(self, carpeta: str) -> int:
        """Abre la carpeta (solo lectura) y devuelve su UIDVALIDITY."""
        ...

    def uids_desde(self, desde_uid: int | None, dias_atras: int) -> list[int]: ...

    def encabezado(self, uid: int) -> bytes: ...

    def traer(self, uid: int) -> bytes: ...

    def cerrar(self) -> None: ...


class BuzonImap:
    def __init__(self, datos: DatosBuzon) -> None:
        try:
            self._c = imaplib.IMAP4_SSL(
                datos.servidor,
                datos.puerto,
                ssl_context=ssl.create_default_context(),
                timeout=datos.timeout,
            )
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ErrorDeCorreo(
                f"No se pudo conectar con {datos.servidor}:{datos.puerto}: revisá el servidor y "
                "el puerto."
            ) from exc
        try:
            self._c.login(datos.usuario, datos.clave)
        except imaplib.IMAP4.error as exc:
            self.cerrar()
            raise ErrorDeCorreo("El correo rechazó el usuario o la contraseña.") from exc

    def elegir(self, carpeta: str) -> int:
        try:
            tipo, _ = self._c.select(f'"{carpeta}"', readonly=True)
        except imaplib.IMAP4.error:
            tipo = "NO"
        if tipo != "OK":
            raise ErrorDeCorreo(f"No existe la carpeta «{carpeta}» en el correo.")
        respuesta = self._c.response("UIDVALIDITY")[1]
        return int(respuesta[0]) if respuesta and respuesta[0] else 0

    def uids_desde(self, desde_uid: int | None, dias_atras: int) -> list[int]:
        if desde_uid is None:
            # IMAP pide el mes en inglés («17-Dec-2026»), sin depender del idioma del servidor.
            dia = date.today() - timedelta(days=dias_atras)
            desde = f"{dia.day:02d}-{_MESES[dia.month - 1]}-{dia.year}"
            tipo, datos = self._c.uid("SEARCH", None, f"SINCE {desde}")  # type: ignore[arg-type]
        else:
            tipo, datos = self._c.uid("SEARCH", None, f"UID {desde_uid + 1}:*")  # type: ignore[arg-type]
        if tipo != "OK":
            raise ErrorDeCorreo("El correo no respondió la búsqueda de mensajes nuevos.")
        uids = [int(x) for x in (datos[0] or b"").split()]
        # «UID n:*» devuelve el último aunque sea menor que n: se filtra.
        return sorted(u for u in uids if desde_uid is None or u > desde_uid)

    def encabezado(self, uid: int) -> bytes:
        """Solo remitente y asunto: alcanza para saber si es una liquidación."""
        return self._fetch(uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")

    def traer(self, uid: int) -> bytes:
        return self._fetch(uid, "(BODY.PEEK[])")

    def _fetch(self, uid: int, que: str) -> bytes:
        tipo, datos = self._c.uid("FETCH", str(uid), que)
        if tipo != "OK":
            raise ErrorDeCorreo("El correo no devolvió un mensaje.")
        for parte in datos:
            if isinstance(parte, tuple) and len(parte) == 2 and isinstance(parte[1], bytes):
                return parte[1]
        raise ErrorDeCorreo("El correo devolvió un mensaje vacío.")

    def cerrar(self) -> None:
        with contextlib.suppress(OSError, imaplib.IMAP4.error):
            self._c.logout()


# Se reemplaza en las pruebas por un buzón falso.
abrir_buzon: Callable[[DatosBuzon], Buzon] = BuzonImap
