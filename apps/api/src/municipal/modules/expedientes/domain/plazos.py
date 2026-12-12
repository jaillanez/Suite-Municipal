"""Plazos por paso del recorrido: cuántos días hábiles tiene una oficina para hacer su parte.

Se cuentan días hábiles de lunes a viernes, desde el día siguiente a que el expediente llegó a la
oficina. Los feriados todavía no se descuentan (no hay un calendario de feriados cargado).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido

PLAZO_MAXIMO = 365


def es_habil(d: date) -> bool:
    return d.weekday() < 5


def sumar_dias_habiles(desde: date, dias: int) -> date:
    """La fecha en que se cumplen `dias` días hábiles contados desde el día siguiente a `desde`."""
    d = desde
    faltan = dias
    while faltan > 0:
        d += timedelta(days=1)
        if es_habil(d):
            faltan -= 1
    return d


def dias_habiles_entre(desde: date, hasta: date) -> int:
    """Días hábiles en (desde, hasta]. Negativo si `hasta` es anterior a `desde`."""
    if hasta < desde:
        return -dias_habiles_entre(hasta, desde)
    n = 0
    d = desde
    while d < hasta:
        d += timedelta(days=1)
        if es_habil(d):
            n += 1
    return n


def validar_plazo(dias: int | None) -> int | None:
    if dias is None:
        return None
    if dias < 1 or dias > PLAZO_MAXIMO:
        raise ExpedienteInvalido(
            f"El plazo tiene que ser de 1 a {PLAZO_MAXIMO} días hábiles, o quedar vacío."
        )
    return dias


def plazo_de_la_parada(plazos: Iterable[int | None]) -> int | None:
    """Pasos seguidos de la misma oficina se hacen juntos: sus plazos se suman. Sin ninguno
    cargado, no hay plazo."""
    cargados = [p for p in plazos if p is not None]
    return sum(cargados) if cargados else None


@dataclass(frozen=True, slots=True)
class EstadoPlazo:
    dias: int
    llego: date
    vence: date
    # Días hábiles que quedan hasta el vencimiento (0 = vence hoy). Si venció, los de atraso.
    restantes: int
    vencido: bool


def estado_plazo(llego: date, dias: int, hoy: date) -> EstadoPlazo:
    vence = sumar_dias_habiles(llego, dias)
    if hoy > vence:
        return EstadoPlazo(dias, llego, vence, dias_habiles_entre(vence, hoy), True)
    return EstadoPlazo(dias, llego, vence, dias_habiles_entre(hoy, vence), False)
