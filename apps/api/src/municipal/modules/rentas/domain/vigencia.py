"""Con qué fecha trabaja Rentas."""

from __future__ import annotations

from datetime import date

# El usuario pidió el 2026-12-27 trabajar desde ese día como si ya fuera enero de 2027, con la OTA
# 2027. Se apaga solo: desde el 01/01/2027 la fecha de trabajo es la de hoy.
ADELANTO = date(2027, 1, 1)


def fecha_de_trabajo(hoy: date) -> date:
    """El día con el que se eligen los valores y se fechan liquidaciones, cargos y planes. Lo que
    ya pasó de verdad (un cobro, un informe subido) usa la fecha real."""
    return max(hoy, ADELANTO)
