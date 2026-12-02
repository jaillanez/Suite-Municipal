"""Fechas en la zona horaria del municipio.

Regla del proyecto:
- Un INSTANTE (cuándo pasó algo: un asiento, un pago, un evento de auditoría) se guarda como
  `timestamptz`, en UTC.
- Una FECHA CALENDARIO (fecha de un comprobante, vencimiento, fecha de corte, ejercicio) se calcula
  y se muestra en la hora local del municipio. Calcularla desde UTC corre el día después de las
  21:00 de Argentina.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


def ahora_utc() -> datetime:
    """El instante actual, con zona UTC, para guardar."""
    return datetime.now(UTC)


def ahora_local(tz: str) -> datetime:
    """El instante actual en la zona del municipio."""
    return datetime.now(ZoneInfo(tz))


def hoy_local(tz: str) -> date:
    """La fecha calendario de hoy en el municipio, no en UTC."""
    return ahora_local(tz).date()


def fecha_local(instante: datetime, tz: str) -> date:
    """La fecha calendario local de un instante guardado. Rechaza instantes sin zona."""
    if instante.tzinfo is None:
        raise ValueError("El instante debe tener zona horaria")
    return instante.astimezone(ZoneInfo(tz)).date()


def formatear_fecha(fecha: date) -> str:
    """Formato acordado para mostrar fechas: dd/mm/aaaa."""
    return fecha.strftime("%d/%m/%Y")
