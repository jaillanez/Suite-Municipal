"""Cuentas de los informes de compras: suba de precios, demoras y cumplimiento de entregas.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from .reglas import CompraInvalida

MAX_AVISO_SUBA = 1000
_DECIMO = Decimal("0.1")


def validar_aviso_suba(pct: int | None) -> int | None:
    if pct is not None and not 1 <= pct <= MAX_AVISO_SUBA:
        raise CompraInvalida(f"El porcentaje del aviso va de 1 a {MAX_AVISO_SUBA}.")
    return pct


def variacion(anterior: Decimal, nuevo: Decimal) -> Decimal | None:
    """Cuánto cambió, en porcentaje con un decimal. None si no hay con qué comparar."""
    if anterior <= 0:
        return None
    return ((nuevo - anterior) * 100 / anterior).quantize(_DECIMO, ROUND_HALF_UP)


def subio_mucho(anterior: Decimal, nuevo: Decimal, limite: int | None) -> bool:
    """Más de `limite` por ciento. Se compara sin redondear: 20 % justo no es más de 20 %."""
    return (
        limite is not None
        and anterior > 0
        and (nuevo - anterior) * 100 > Decimal(limite) * anterior
    )


# --- Demoras -----------------------------------------------------------------------------------


class Hito(StrEnum):
    """Lo que va quedando hecho en una compra, en orden."""

    CONFIRMADO = "confirmado"
    ADJUDICADO = "adjudicado"
    PREVENTIVA = "preventiva"
    FACTIBILIDAD = "factibilidad"
    INTERVENCION = "intervencion"
    DICTAMEN = "dictamen"
    DECRETO = "decreto"
    ORDEN_COMPRA = "orden_compra"
    ENTREGA = "entrega"
    FACTURA = "factura"
    COMPROMISO = "compromiso"
    ORDEN_PAGO = "orden_pago"
    PAGO = "pago"


HITOS = tuple(Hito)
# Cada paso va del hito anterior al suyo. Si la compra se entrega en partes, cuenta la primera.
ETIQUETA_PASO: dict[Hito, str] = {
    Hito.ADJUDICADO: "Cotizar y adjudicar",
    Hito.PREVENTIVA: "Imputación preventiva",
    Hito.FACTIBILIDAD: "Factibilidad financiera",
    Hito.INTERVENCION: "Intervención de Auditoría",
    Hito.DICTAMEN: "Dictamen legal",
    Hito.DECRETO: "Decreto",
    Hito.ORDEN_COMPRA: "Orden de compra",
    Hito.ENTREGA: "Primera entrega",
    Hito.FACTURA: "Primera factura",
    Hito.COMPROMISO: "Compromiso",
    Hito.ORDEN_PAGO: "Orden de pago",
    Hito.PAGO: "Intervención y primer pago",
}


def dias_por_paso(hitos: Mapping[Hito, date]) -> dict[Hito, int]:
    """Días corridos de cada paso ya hecho. Se saltea el que no se puede medir: falta un extremo o
    quedó al revés porque se rehízo un paso anterior."""
    salida: dict[Hito, int] = {}
    for anterior, hito in zip(HITOS, HITOS[1:], strict=False):
        if anterior in hitos and hito in hitos:
            dias = (hitos[hito] - hitos[anterior]).days
            if dias >= 0:
                salida[hito] = dias
    return salida


def en_espera(hitos: Mapping[Hito, date], hoy: date) -> tuple[Hito, int] | None:
    """El paso que falta y hace cuántos días espera. None: ya se pagó o no arrancó."""
    if Hito.CONFIRMADO not in hitos:
        return None
    for anterior, hito in zip(HITOS, HITOS[1:], strict=False):
        if hito not in hitos:
            return hito, max(0, (hoy - hitos[anterior]).days)
    return None


@dataclass(frozen=True, slots=True)
class Demora:
    cantidad: int
    promedio: Decimal
    maximo: int


def resumir(dias: Iterable[int]) -> Demora | None:
    todos = list(dias)
    if not todos:
        return None
    promedio = (Decimal(sum(todos)) / len(todos)).quantize(_DECIMO, ROUND_HALF_UP)
    return Demora(len(todos), promedio, max(todos))


# --- Entregas ----------------------------------------------------------------------------------


class Cumplimiento(StrEnum):
    A_TIEMPO = "a_tiempo"
    TARDE = "tarde"
    ATRASADA = "atrasada"
    INCOMPLETA = "incompleta"
    PENDIENTE = "pendiente"
    SIN_FECHA = "sin_fecha"


ETIQUETA_CUMPLIMIENTO: dict[Cumplimiento, str] = {
    Cumplimiento.A_TIEMPO: "Entregó a tiempo",
    Cumplimiento.TARDE: "Entregó tarde",
    Cumplimiento.ATRASADA: "Atrasada",
    Cumplimiento.INCOMPLETA: "Cerrada sin entregar todo",
    Cumplimiento.PENDIENTE: "En plazo",
    Cumplimiento.SIN_FECHA: "Sin fecha límite",
}


def cumplimiento(
    limite: date | None, completa_el: date | None, *, cerrada: bool, hoy: date
) -> tuple[Cumplimiento, int]:
    """Cómo cumplió una orden y con cuántos días de atraso. `completa_el`: cuándo llegó lo último;
    None si todavía falta algo."""
    if completa_el is None and cerrada:
        return Cumplimiento.INCOMPLETA, 0
    if limite is None:
        return Cumplimiento.SIN_FECHA, 0
    if completa_el is not None:
        atraso = (completa_el - limite).days
        return (Cumplimiento.TARDE, atraso) if atraso > 0 else (Cumplimiento.A_TIEMPO, 0)
    atraso = (hoy - limite).days
    return (Cumplimiento.ATRASADA, atraso) if atraso > 0 else (Cumplimiento.PENDIENTE, 0)
