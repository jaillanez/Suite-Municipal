"""Liquidación de aranceles: numeración, código de barras, datos de quien paga y estado.

El código de barras es propio de 1908 y solo lo lee nuestra caja. Son 16 números: «1908», el año
(4), el número (7) y un verificador. No es el de las boletas de Rentas (50 números, desde 6404)
ni sirve para pagar en Rapipago o Pago Fácil. Lleva solo números para que el lector lo escriba igual
con cualquier configuración de teclado.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum

from municipal.modules.rentas.domain.catalogo import RentasInvalida

MAXIMO_RENGLONES = 20
LARGO_CONTRIBUYENTE = 200
LARGO_REFERENCIA = 200
_DOCUMENTO = re.compile(r"^[0-9]{7,11}$")
PREFIJOS_CUIT_PERSONA = ("20", "23", "24", "25", "26", "27")
PREFIJO_BARRAS = "1908"
_BARRAS = re.compile(rf"^{PREFIJO_BARRAS}([0-9]{{4}})([0-9]{{7}})([0-9])$")
_COMERCIO = re.compile(r"^[0-9A-Z][0-9A-Z./-]{0,19}$")
_NUMERO = re.compile(r"^(?:A\s*-?\s*)?([0-9]{1,7})\s*/\s*([0-9]{4})$", re.IGNORECASE)


class Objeto(StrEnum):
    """Sobre qué es el arancel."""

    INMUEBLE = "inmueble"
    COMERCIO = "comercio"
    NINGUNO = "ninguno"


ETIQUETA_OBJETO = {
    Objeto.INMUEBLE: "Nomenclatura catastral",
    Objeto.COMERCIO: "N.º de comercio",
    Objeto.NINGUNO: "",
}


class Estado(StrEnum):
    PENDIENTE = "pendiente"
    COBRADA = "cobrada"
    VENCIDA = "vencida"
    ANULADA = "anulada"


def _verificador(numeros: str) -> str:
    """Pesos 3 y 1 alternados desde la derecha: descubre cualquier número mal leído."""
    suma = sum(int(d) * (1 if i % 2 else 3) for i, d in enumerate(reversed(numeros)))
    return str(-suma % 10)


def numero_visible(anio: int, numero: int) -> str:
    """«A-000012/2027». La letra la distingue del recibo de caja, que se numera parecido."""
    return f"A-{numero:06d}/{anio}"


def leer_numero_liquidacion(texto: str) -> tuple[int, int] | None:
    """(año, número) de lo que se escribió o de lo que leyó el lector; None si no es ninguno."""
    b = _BARRAS.match(re.sub(r"\s", "", texto))
    if b is not None:
        codigo = b.group(0)
        if _verificador(codigo[:-1]) != b.group(3):
            return None
        return int(b.group(1)), int(b.group(2))
    m = _NUMERO.match(texto.strip())
    return None if m is None else (int(m.group(2)), int(m.group(1)))


def codigo_barras(anio: int, numero: int) -> str:
    base = f"{PREFIJO_BARRAS}{anio:04d}{numero:07d}"
    return base + _verificador(base)


def estado(*, anulada: bool, cobrada: bool, vence_el: date, hoy: date) -> Estado:
    if anulada:
        return Estado.ANULADA
    if cobrada:
        return Estado.COBRADA
    return Estado.VENCIDA if vence_el < hoy else Estado.PENDIENTE


def validar_contribuyente(valor: str) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) < 3:
        raise RentasInvalida("Escribí a nombre de quién va (nombre y apellido o razón social).")
    if len(limpio) > LARGO_CONTRIBUYENTE:
        raise RentasInvalida("El nombre es demasiado largo.")
    return limpio


def validar_documento(valor: str) -> str:
    limpio = re.sub(r"[\s.\-]", "", valor)
    if not _DOCUMENTO.match(limpio):
        raise RentasInvalida("Escribí el DNI o CUIT, con 7 a 11 números.")
    return limpio


def dni_de(documento: str) -> str | None:
    """Los 8 números del DNI de un documento ya validado, también cuando es el CUIT de una persona.
    None si es de una empresa o no se puede saber."""
    if len(documento) in (7, 8):
        return documento.zfill(8)
    if len(documento) == 11 and documento.startswith(PREFIJOS_CUIT_PERSONA):
        return documento[2:10]
    return None


def validar_referencia(valor: str) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) > LARGO_REFERENCIA:
        raise RentasInvalida(f"La referencia no puede superar {LARGO_REFERENCIA} caracteres.")
    return limpio


def validar_objeto(objeto: Objeto, numero: str) -> str:
    """El número del inmueble o del comercio. «Ninguno» no lleva (por ejemplo, un sellado)."""
    if objeto is Objeto.NINGUNO:
        return ""
    if objeto is Objeto.INMUEBLE:
        limpio = re.sub(r"[\s.\-/]", "", numero)
        # Hoy las boletas traen 12; la OTA 2027 adopta la de 15.
        if not (limpio.isascii() and limpio.isdigit() and len(limpio) in (12, 15)):
            raise RentasInvalida("La nomenclatura catastral lleva 12 o 15 números.")
        return limpio
    limpio = "".join(numero.split()).upper()
    if not _COMERCIO.match(limpio):
        raise RentasInvalida("Escribí el número de comercio, con hasta 20 números o letras.")
    return limpio
