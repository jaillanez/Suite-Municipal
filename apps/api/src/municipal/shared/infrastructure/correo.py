"""Envío de correo por SMTP (biblioteca estándar, sin dependencias nuevas).

Nunca se loguea el destinatario ni el cuerpo: pueden tener datos personales o enlaces privados.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from functools import lru_cache
from typing import Protocol

from municipal.config import Settings, get_settings

logger = logging.getLogger("municipal.correo")


@dataclass(frozen=True, slots=True)
class Mensaje:
    destinatario: str
    asunto: str
    texto: str


class Correo(Protocol):
    def enviar(self, mensaje: Mensaje) -> bool: ...


class CorreoSmtp:
    def __init__(self, settings: Settings) -> None:
        self._cfg = settings

    def enviar(self, mensaje: Mensaje) -> bool:
        cfg = self._cfg
        if cfg.correo_modo == "desactivado":
            logger.info("Correo no enviado (envío desactivado): %s", mensaje.asunto)
            return False
        email = EmailMessage()
        email["From"] = cfg.correo_remitente
        email["To"] = mensaje.destinatario
        email["Subject"] = mensaje.asunto
        email.set_content(mensaje.texto)
        try:
            with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as smtp:
                if cfg.smtp_starttls:
                    smtp.starttls(context=ssl.create_default_context())
                if cfg.smtp_usuario:
                    smtp.login(cfg.smtp_usuario, cfg.smtp_password.get_secret_value())
                smtp.send_message(email)
        except OSError, smtplib.SMTPException:
            logger.exception("No se pudo enviar el correo «%s»", mensaje.asunto)
            return False
        return True


@lru_cache
def get_correo() -> Correo:
    return CorreoSmtp(get_settings())
