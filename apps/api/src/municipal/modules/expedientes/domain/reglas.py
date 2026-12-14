"""Reglas del expediente: carátula, actuaciones con folio, pases entre oficinas y archivo.

El circuito sale del expediente real 8192-D-2026 (compra directa) y del archivo «Ciclo del
Expediente»: cada oficina agrega sus actuaciones, que se folian en orden, y da pase a la siguiente;
la oficina que lo recibe lo confirma. El número lo da el sistema al registrar la carátula,
correlativo por año y desde 1 cada 1 de enero (pedido del 07/12/2026). Los expedientes que ya
traen número del sistema anterior se registran con ese número.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class ExpedienteInvalido(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class EstadoExpediente(StrEnum):
    EN_OFICINA = "en_oficina"  # está en una oficina, que puede actuar
    EN_PASE = "en_pase"  # se le dio pase y la oficina de destino todavía no lo recibió
    ARCHIVADO = "archivado"
    AGREGADO = "agregado"  # se unió a otro expediente: no circula solo


ETIQUETA_ESTADO: dict[EstadoExpediente, str] = {
    EstadoExpediente.EN_OFICINA: "En oficina",
    EstadoExpediente.EN_PASE: "En pase, sin recibir",
    EstadoExpediente.ARCHIVADO: "Archivado",
    EstadoExpediente.AGREGADO: "Agregado a otro expediente",
}


class TipoActuacion(StrEnum):
    NOTA = "nota"  # nota, informe, dictamen, documento agregado
    PASE = "pase"  # providencia de pase a otra oficina
    ARCHIVO = "archivo"  # se archiva
    DESARCHIVO = "desarchivo"  # se reabre
    APROBACION = "aprobacion"  # el OK de una oficina (Intendencia, una Secretaría)
    DEVOLUCION = "devolucion"  # pase de vuelta a una oficina anterior del flujo, con motivo
    AGREGACION = "agregacion"  # se une otro expediente (o, en el agregado, a cuál se unió)
    DESAGREGACION = "separacion"  # se separa un expediente que estaba agregado


ETIQUETA_ACTUACION: dict[TipoActuacion, str] = {
    TipoActuacion.NOTA: "Actuación",
    TipoActuacion.PASE: "Pase",
    TipoActuacion.ARCHIVO: "Archivo",
    TipoActuacion.DESARCHIVO: "Desarchivo",
    TipoActuacion.APROBACION: "Aprobación",
    TipoActuacion.DEVOLUCION: "Devolución",
    TipoActuacion.AGREGACION: "Agregación",
    TipoActuacion.DESAGREGACION: "Desagregación",
}

LARGO_ASUNTO = 500
LARGO_TEXTO = 4000
# Texto de una nota (actuación): un dictamen o un informe con formato puede ser largo.
LARGO_NOTA = 20_000
LARGO_MOTIVO = 1000
MAX_FOJAS_ACTUACION = 500
MAX_FOJAS_INICIALES = 5000
MAX_ADJUNTOS = 10
NUMERO_MAXIMO = 9_999_999
# Entre todos los adjuntos de una actuación (lo que acepta el frontend en un envío).
MAX_TOTAL_ADJUNTOS = 30 * 1024 * 1024
_LETRA = re.compile(r"^[A-ZÑ]{1,6}$")
_CODIGO_OFICINA = re.compile(r"^[A-Z0-9]{2,12}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def texto(valor: str | None) -> str:
    """Una línea: espacios repetidos y saltos se reducen a uno."""
    return " ".join((valor or "").split())


def texto_largo(valor: str | None, que: str, minimo: int, maximo: int) -> str:
    """Texto con saltos de línea conservados; recorta espacios de los extremos."""
    limpio = (valor or "").strip()
    if len(limpio) < minimo:
        raise ExpedienteInvalido(f"Escribí {que} (al menos {minimo} caracteres).")
    if len(limpio) > maximo:
        raise ExpedienteInvalido(f"{que.capitalize()} no puede superar {maximo} caracteres.")
    return limpio


# --- Carátula ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Caratula:
    numero: int
    letra: str
    anio: int
    asunto: str
    fecha: date
    fojas_iniciales: int


def validar_caratula(
    *,
    numero: int,
    letra: str,
    anio: int,
    asunto: str,
    fecha: date,
    fojas_iniciales: int,
    hoy: date,
) -> Caratula:
    if not 1 <= numero <= NUMERO_MAXIMO:
        raise ExpedienteInvalido("El número de expediente tiene que ser un entero positivo.")
    letra_limpia = texto(letra).upper()
    if not _LETRA.fullmatch(letra_limpia):
        raise ExpedienteInvalido(
            "La letra del expediente son de 1 a 6 letras (por ejemplo, D o CONT)."
        )
    if not 2000 <= anio <= hoy.year:
        raise ExpedienteInvalido(f"El año del expediente tiene que estar entre 2000 y {hoy.year}.")
    if fecha > hoy:
        raise ExpedienteInvalido("La fecha de la carátula no puede ser posterior a hoy.")
    if fecha.year != anio:
        raise ExpedienteInvalido(
            "La fecha de la carátula tiene que ser del mismo año del expediente."
        )
    if not 0 <= fojas_iniciales <= MAX_FOJAS_INICIALES:
        raise ExpedienteInvalido(
            f"Las fojas que ya tiene en papel van de 0 a {MAX_FOJAS_INICIALES}."
        )
    asunto_limpio = texto(asunto)
    if not 5 <= len(asunto_limpio) <= LARGO_ASUNTO:
        raise ExpedienteInvalido(f"El asunto debe tener entre 5 y {LARGO_ASUNTO} caracteres.")
    return Caratula(numero, letra_limpia, anio, asunto_limpio, fecha, fojas_iniciales)


def siguiente_libre(ultimo: int, usados: set[int]) -> int:
    """Próximo número automático: el que sigue al último dado, salteando los que ya se cargaron
    a mano con número del sistema anterior (para que nunca se repita un número en el año)."""
    n = ultimo + 1
    while n in usados:
        n += 1
    if n > NUMERO_MAXIMO:
        raise ExpedienteInvalido("Se agotó la numeración de expedientes del año.")
    return n


def validar_proximo(proximo: int) -> int:
    if isinstance(proximo, bool) or not 1 <= proximo <= NUMERO_MAXIMO:
        raise ExpedienteInvalido(f"El próximo número va de 1 a {NUMERO_MAXIMO}.")
    return proximo


def identificacion(numero: int, letra: str, anio: int) -> str:
    """Como se escribe en la carátula: 8192-D-2026."""
    return f"{numero}-{letra}-{anio}"


def interpretar_identificacion(consulta: str) -> tuple[int, str | None, int | None] | None:
    """Reconoce «8192», «8192-D» o «8192-D-2026» (con guiones, barras o espacios)."""
    partes = [p for p in re.split(r"[\s/\-]+", consulta.strip().upper()) if p]
    if not partes or not partes[0].isdigit() or len(partes) > 3:
        return None
    numero = int(partes[0])
    letra: str | None = None
    anio: int | None = None
    for p in partes[1:]:
        if p.isdigit() and len(p) == 4:
            anio = int(p)
        elif _LETRA.fullmatch(p):
            letra = p
        else:
            return None
    return numero, letra, anio


# --- Folios ------------------------------------------------------------------------------------


def validar_fojas(fojas: int) -> int:
    if not 1 <= fojas <= MAX_FOJAS_ACTUACION:
        raise ExpedienteInvalido(f"Las fojas de una actuación van de 1 a {MAX_FOJAS_ACTUACION}.")
    return fojas


def foliar(ultimo_folio: int, fojas: int) -> tuple[int | None, int | None, int]:
    """Folio desde, folio hasta y nuevo último folio. Sin fojas no se consume folio."""
    if fojas == 0:
        return None, None, ultimo_folio
    desde = ultimo_folio + 1
    hasta = ultimo_folio + fojas
    return desde, hasta, hasta


# --- Quién puede hacer qué ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Situacion:
    """Dónde está el expediente, para decidir qué puede hacer cada oficina."""

    estado: EstadoExpediente
    oficina_actual: str
    pase_destino: str | None  # destino del pase pendiente, si hay


def exigir_en_oficina(s: Situacion, oficinas_del_usuario: frozenset[str]) -> None:
    """Agregar actuaciones, dar pase y archivar: solo la oficina que lo tiene."""
    if s.estado == EstadoExpediente.ARCHIVADO:
        raise ExpedienteInvalido("El expediente está archivado. Primero hay que desarchivarlo.")
    if s.estado == EstadoExpediente.EN_PASE:
        raise ExpedienteInvalido(
            "El expediente está en pase: la oficina de destino tiene que recibirlo primero."
        )
    if s.estado == EstadoExpediente.AGREGADO:
        raise ExpedienteInvalido(
            "El expediente está agregado a otro: se actúa en el expediente principal."
        )
    if s.oficina_actual not in oficinas_del_usuario:
        raise SinPermisoExpediente("El expediente no está en tu oficina.")


def exigir_destino(s: Situacion, oficinas_del_usuario: frozenset[str]) -> None:
    """Recibir: solo la oficina de destino del pase pendiente."""
    if s.estado != EstadoExpediente.EN_PASE or s.pase_destino is None:
        raise ExpedienteInvalido("El expediente no tiene un pase pendiente de recibir.")
    if s.pase_destino not in oficinas_del_usuario:
        raise SinPermisoExpediente("El pase no está dirigido a tu oficina.")


def validar_destino(origen: str, destino: str, destino_activo: bool) -> None:
    if destino == origen:
        raise ExpedienteInvalido("Elegí una oficina distinta de la que tiene el expediente.")
    if not destino_activo:
        raise ExpedienteInvalido("Elegí una oficina de destino válida.")


class SinPermisoExpediente(PermissionError):
    """El usuario no puede hacer esta acción. El mensaje es para el usuario."""


# --- Oficinas e integrantes --------------------------------------------------------------------


def validar_oficina(codigo: str, nombre: str) -> tuple[str, str]:
    cod = texto(codigo).upper()
    if not _CODIGO_OFICINA.fullmatch(cod):
        raise ExpedienteInvalido(
            "El código de oficina son de 2 a 12 letras o números, sin espacios."
        )
    nom = texto(nombre)
    if not 3 <= len(nom) <= 120:
        raise ExpedienteInvalido("El nombre de la oficina debe tener entre 3 y 120 caracteres.")
    return cod, nom


def validar_letra_oficina(letra: str | None, codigo: str | None = None) -> str | None:
    """Letra del número de expediente de una oficina. Vacía: el código de la oficina si son solo
    letras (hasta 6); si no, queda sin letra."""
    limpia = texto(letra or "").upper()
    if not limpia:
        cod = texto(codigo or "").upper()
        return cod if _LETRA.fullmatch(cod) else None
    if not _LETRA.fullmatch(limpia):
        raise ExpedienteInvalido(
            "La letra de la oficina son de 1 a 6 letras (por ejemplo, D o CONT)."
        )
    return limpia


def validar_integrante(email: str, nombre: str) -> tuple[str, str]:
    correo = email.strip().lower()
    if len(correo) > 254 or not _EMAIL.fullmatch(correo):
        raise ExpedienteInvalido(
            "Escribí un correo válido (el mismo con el que la persona ingresa)."
        )
    nom = texto(nombre)
    if not 3 <= len(nom) <= 160:
        raise ExpedienteInvalido("El nombre debe tener entre 3 y 160 caracteres.")
    return correo, nom


# --- Adjuntos ----------------------------------------------------------------------------------

TIPOS_ADJUNTO: dict[str, str] = {
    "application/pdf": "PDF",
    "image/jpeg": "JPG",
    "image/png": "PNG",
}


def tipo_por_contenido(contenido: bytes) -> str | None:
    """Tipo real del archivo según sus primeros bytes (no se confía en la extensión)."""
    if contenido.startswith(b"%PDF-"):
        return "application/pdf"
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


@dataclass(frozen=True, slots=True)
class Adjunto:
    nombre_archivo: str
    tipo: str
    contenido: bytes


def validar_adjunto(nombre_archivo: str, contenido: bytes, tamano_maximo: int) -> Adjunto:
    nombre = re.sub(r"[^\w.\- ]", "_", nombre_archivo.strip())[:150] or "archivo"
    if not contenido:
        raise ExpedienteInvalido(f"{nombre}: el archivo está vacío.")
    if len(contenido) > tamano_maximo:
        mb = tamano_maximo // (1024 * 1024)
        raise ExpedienteInvalido(f"{nombre}: el archivo supera {mb} MB.")
    tipo = tipo_por_contenido(contenido)
    if tipo is None:
        raise ExpedienteInvalido(f"{nombre}: solo se aceptan archivos PDF, JPG o PNG.")
    return Adjunto(nombre, tipo, contenido)
