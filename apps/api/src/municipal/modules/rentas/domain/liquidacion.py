"""Liquidación de aranceles: numeración, datos de quien paga y estado.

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
_NUMERO = re.compile(r"^(?:A\s*-?\s*)?([0-9]{1,7})\s*/\s*([0-9]{4})$", re.IGNORECASE)


class Estado(StrEnum):
    PENDIENTE = "pendiente"
    COBRADA = "cobrada"
    VENCIDA = "vencida"
    ANULADA = "anulada"


def numero_visible(anio: int, numero: int) -> str:
    """«A-000012/2027». La letra la distingue del recibo de caja, que se numera parecido."""
    return f"A-{numero:06d}/{anio}"


def leer_numero_liquidacion(texto: str) -> tuple[int, int] | None:
    """(año, número), o None si no tiene la forma de un número de liquidación."""
    m = _NUMERO.match(texto.strip())
    return None if m is None else (int(m.group(2)), int(m.group(1)))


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


def validar_referencia(valor: str) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) > LARGO_REFERENCIA:
        raise RentasInvalida(f"La referencia no puede superar {LARGO_REFERENCIA} caracteres.")
    return limpio
