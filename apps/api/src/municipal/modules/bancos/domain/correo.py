"""Correo donde llegan las liquidaciones (por ejemplo, rentas@…): qué correos se toman y cómo se
leen.

Todos los días, a la hora configurada (por defecto 7:00, hora de San Juan), 1908 entra al
buzón por IMAP, trae los correos nuevos cuyo remitente o asunto contiene alguna de las frases
configuradas (por ejemplo «Pago Fácil» o «Servicio Electrónico de Pago») y los deja, con sus
adjuntos, en la **bandeja de liquidaciones** para que Tesorería los revise. No borra ni marca
nada en el buzón.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from enum import StrEnum

from municipal.modules.bancos.domain.reglas import BancoInvalido

LARGO_SERVIDOR = 200
LARGO_USUARIO = 200
LARGO_CARPETA = 100
LARGO_FRASE = 100
MAXIMO_FRASES = 50
MAXIMO_CARPETAS = 30
LARGO_TEXTO = 20000
LARGO_ASUNTO = 500
LARGO_REMITENTE = 300
LARGO_NOTA = 500
MAXIMO_ADJUNTO = 10 * 1024 * 1024
MAXIMO_ADJUNTOS = 20
EXTENSIONES = (".pdf", ".xls", ".xlsx", ".csv", ".txt", ".zip", ".xml", ".jpg", ".jpeg", ".png")
HORA_POR_DEFECTO = time(7, 0)
_SERVIDOR = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")
_HORA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class Estado(StrEnum):
    PENDIENTE = "pendiente"
    REVISADO = "revisado"
    DESCARTADO = "descartado"


ETIQUETA_ESTADO = {
    Estado.PENDIENTE: "Pendiente de revisión",
    Estado.REVISADO: "Revisada",
    Estado.DESCARTADO: "Descartada (no es una liquidación)",
}


def validar_servidor(valor: str | None) -> str:
    limpio = (valor or "").strip().lower()
    if not limpio:
        raise BancoInvalido(
            "Completá el servidor de correo (IMAP), por ejemplo «mail.rivadavia.gob.ar»."
        )
    if len(limpio) > LARGO_SERVIDOR or not _SERVIDOR.match(limpio):
        raise BancoInvalido(
            "El servidor de correo no es válido: es un nombre como «mail.dominio.gob.ar»."
        )
    return limpio


def validar_puerto(valor: int | str | None) -> int:
    try:
        n = int(str(valor).strip())
    except (TypeError, ValueError) as exc:
        raise BancoInvalido("El puerto es un número (por lo general 993).") from exc
    if not 1 <= n <= 65535:
        raise BancoInvalido("El puerto va de 1 a 65535 (por lo general 993).")
    return n


def validar_usuario(valor: str | None) -> str:
    limpio = (valor or "").strip()
    if not limpio:
        raise BancoInvalido(
            "Completá el usuario del correo (por lo general, la dirección completa)."
        )
    if len(limpio) > LARGO_USUARIO or any(c.isspace() for c in limpio):
        raise BancoInvalido("El usuario del correo no es válido.")
    return limpio


def validar_carpeta(valor: str | None) -> str:
    limpio = (valor or "").strip() or "INBOX"
    if len(limpio) > LARGO_CARPETA or any(c in limpio for c in '"\r\n\\'):
        raise BancoInvalido("La carpeta del correo no es válida (por lo general, «INBOX»).")
    return limpio


def leer_carpetas(texto: str | None) -> list[str]:
    """Una carpeta por renglón (por ejemplo «INBOX.PAGO FACIL»); vacío: la bandeja de entrada."""
    salida: list[str] = []
    for renglon in (texto or "").splitlines():
        if not renglon.strip():
            continue
        carpeta = validar_carpeta(renglon)
        if carpeta not in salida:
            salida.append(carpeta)
    if len(salida) > MAXIMO_CARPETAS:
        raise BancoInvalido(f"Son hasta {MAXIMO_CARPETAS} carpetas.")
    return salida or ["INBOX"]


def leer_frases(texto: str | None) -> list[str]:
    """Una frase por renglón; se compara sin distinguir mayúsculas ni acentos. Sin frases se
    toman todos los correos de las carpetas configuradas."""
    salida: list[str] = []
    for renglon in (texto or "").splitlines():
        frase = " ".join(renglon.split())
        if not frase:
            continue
        if len(frase) > LARGO_FRASE:
            raise BancoInvalido(f"Cada frase tiene hasta {LARGO_FRASE} caracteres.")
        if frase.lower() not in {f.lower() for f in salida}:
            salida.append(frase)
    if len(salida) > MAXIMO_FRASES:
        raise BancoInvalido(f"Son hasta {MAXIMO_FRASES} frases.")
    return salida


def leer_hora(valor: str | None) -> time:
    m = _HORA.match((valor or "").strip())
    if not m:
        raise BancoInvalido("La hora va como 07:00.")
    return time(int(m.group(1)), int(m.group(2)))


def validar_nota(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_NOTA:
        raise BancoInvalido(f"La nota tiene hasta {LARGO_NOTA} caracteres.")
    return limpio


def leer_estado(valor: str | None) -> Estado:
    try:
        return Estado((valor or "").strip().lower())
    except ValueError as exc:
        raise BancoInvalido("Estado desconocido.") from exc


def _normal(texto: str) -> str:
    tabla = str.maketrans("áéíóúüñÁÉÍÓÚÜÑ", "aeiouunAEIOUUN")
    return " ".join(texto.translate(tabla).lower().split())


def coincide(remitente: str, asunto: str, frases: list[str]) -> bool:
    if not frases:
        return True
    donde = _normal(f"{remitente} {asunto}")
    return any(_normal(f) in donde for f in frases)


def toca_leer(ahora: datetime, hora: time, ultimo_dia: date | None) -> bool:
    """Si ya pasó la hora del día (hora local) y hoy todavía no se leyó."""
    return ahora.time() >= hora and (ultimo_dia is None or ultimo_dia < ahora.date())


INICIO_ADJUNTO = 1024  # bytes que alcanzan para reconocer el archivo


def tipo_real(declarado: str, inicio: bytes) -> str:
    """El tipo del archivo según su contenido.

    Algunos correos mandan el PDF con un tipo genérico («application/octet-stream»): lo que dice
    el correo solo vale cuando el contenido no se reconoce.
    """
    if inicio.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if inicio.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if b"%PDF-" in inicio[:INICIO_ADJUNTO]:
        return "application/pdf"
    return declarado


@dataclass(frozen=True, slots=True)
class Adjunto:
    nombre: str
    tipo: str
    contenido: bytes


@dataclass(frozen=True, slots=True)
class MensajeLeido:
    message_id: str
    remitente: str
    asunto: str
    fecha: datetime | None
    texto: str
    adjuntos: list[Adjunto] = field(default_factory=list)
    omitidos: list[str] = field(default_factory=list)  # adjuntos que no se guardan (y por qué)


def _limpio(texto: object, largo: int) -> str:
    return " ".join(str(texto or "").split())[:largo]


def leer_mensaje(crudo: bytes, uid: int) -> MensajeLeido:
    """Lee un correo tal como lo devuelve el servidor (RFC 822)."""
    msg = message_from_bytes(crudo, policy=policy.default)
    assert isinstance(msg, EmailMessage)
    mid = _limpio(msg.get("Message-ID"), 300) or f"sin-id-uid-{uid}"
    fecha: datetime | None
    try:
        fecha = parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
    except TypeError, ValueError:
        fecha = None
    cuerpo = msg.get_body(preferencelist=("plain", "html"))
    texto = ""
    if cuerpo is not None:
        try:
            texto = str(cuerpo.get_content())
        except LookupError, ValueError:
            texto = ""
        if cuerpo.get_content_type() == "text/html":
            texto = re.sub(r"<[^>]+>", " ", texto)
    adjuntos: list[Adjunto] = []
    omitidos: list[str] = []
    for parte in msg.iter_attachments():
        nombre = (
            _limpio(parte.get_filename() or "adjunto", 255).replace("/", "_").replace("\\", "_")
        )
        if not nombre.lower().endswith(EXTENSIONES):
            omitidos.append(f"{nombre} (tipo de archivo no admitido)")
            continue
        contenido = parte.get_payload(decode=True) or b""
        if not isinstance(contenido, bytes):
            omitidos.append(f"{nombre} (no se pudo leer)")
            continue
        if len(contenido) > MAXIMO_ADJUNTO:
            omitidos.append(f"{nombre} (supera los 10 MB)")
            continue
        if len(adjuntos) >= MAXIMO_ADJUNTOS:
            omitidos.append(f"{nombre} (demasiados adjuntos)")
            continue
        adjuntos.append(Adjunto(nombre, _limpio(parte.get_content_type(), 100), contenido))
    return MensajeLeido(
        message_id=mid,
        remitente=_limpio(msg.get("From"), LARGO_REMITENTE),
        asunto=_limpio(msg.get("Subject"), LARGO_ASUNTO),
        fecha=fecha,
        texto=texto.strip()[:LARGO_TEXTO],
        adjuntos=adjuntos,
        omitidos=omitidos,
    )


def leer_encabezado(crudo: bytes) -> tuple[str, str]:
    """Remitente y asunto de un encabezado traído solo (``HEADER.FIELDS (FROM SUBJECT)``)."""
    msg = message_from_bytes(crudo, policy=policy.default)
    return _limpio(msg.get("From"), LARGO_REMITENTE), _limpio(msg.get("Subject"), LARGO_ASUNTO)


def resumen_lectura(revisados: int, guardados: int, repetidos: int, quedan: bool) -> str:
    """Lo que se muestra como resultado de la última lectura."""
    if revisados == 0:
        texto = "No había correos nuevos."
    else:
        texto = (
            f"Se revisaron {revisados} correo{'s' if revisados != 1 else ''} nuevo"
            f"{'s' if revisados != 1 else ''}: {guardados} a la bandeja"
        )
        if repetidos:
            texto += f" ({repetidos} ya estaban)"
        texto += "."
    if quedan:
        texto += " Quedan más correos: se siguen leyendo en la próxima lectura."
    return texto


# --- Liquidaciones subidas a mano -------------------------------------------------------------
# Algunas liquidaciones no llegan por correo: se bajan de la página del canal (por ejemplo Pago
# Fácil o Plus Pago) y Tesorería las sube a la misma bandeja.

LARGO_ORIGEN = 60
MAXIMO_ARCHIVOS_SUBIDA = 5
PREFIJO_SUBIDA = "subida-"  # message_id de lo subido a mano (no choca con un Message-ID real)
CARPETA_SUBIDA = "Subida a mano"

_TIPOS = {
    ".pdf": "application/pdf",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".zip": "application/zip",
    ".xml": "application/xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


def validar_origen(valor: str | None) -> str:
    """De dónde salió la liquidación (por ejemplo «Pago Fácil»)."""
    limpio = _limpio(valor, LARGO_ORIGEN + 1)
    if not limpio:
        raise BancoInvalido("Elegí de qué canal es la liquidación (por ejemplo «Pago Fácil»).")
    if len(limpio) > LARGO_ORIGEN:
        raise BancoInvalido(f"El canal no puede tener más de {LARGO_ORIGEN} caracteres.")
    return limpio


def validar_archivos(archivos: list[tuple[str, bytes]]) -> list[Adjunto]:
    """Revisa los archivos subidos: cantidad, nombre, tipo y tamaño."""
    if not archivos:
        raise BancoInvalido("Elegí el archivo de la liquidación.")
    if len(archivos) > MAXIMO_ARCHIVOS_SUBIDA:
        raise BancoInvalido(f"Se pueden subir hasta {MAXIMO_ARCHIVOS_SUBIDA} archivos por vez.")
    salida: list[Adjunto] = []
    for nombre_crudo, contenido in archivos:
        nombre = _limpio(nombre_crudo, 255).replace("/", "_").replace("\\", "_")
        if not nombre:
            raise BancoInvalido("Hay un archivo sin nombre.")
        extension = "." + nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
        if extension not in EXTENSIONES:
            raise BancoInvalido(
                f"«{nombre}»: ese tipo de archivo no se admite. Se aceptan PDF, Excel, CSV, "
                "texto, ZIP, XML e imágenes."
            )
        if not contenido:
            raise BancoInvalido(f"«{nombre}» está vacío.")
        if len(contenido) > MAXIMO_ADJUNTO:
            raise BancoInvalido(f"«{nombre}» supera los 10 MB.")
        salida.append(Adjunto(nombre, _TIPOS[extension], contenido))
    return salida
