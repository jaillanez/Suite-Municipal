"""Plazos por paso: días hábiles de lunes a viernes."""

from __future__ import annotations

from datetime import date

import pytest

from municipal.modules.expedientes.domain.plazos import (
    dias_habiles_entre,
    estado_plazo,
    plazo_de_la_parada,
    sumar_dias_habiles,
    validar_plazo,
)
from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido

VIERNES = date(2026, 12, 11)


def test_sumar_dias_habiles_salta_fin_de_semana() -> None:
    assert sumar_dias_habiles(VIERNES, 1) == date(2026, 12, 14)  # lunes
    assert sumar_dias_habiles(VIERNES, 5) == date(2026, 12, 18)
    assert sumar_dias_habiles(date(2026, 12, 12), 1) == date(2026, 12, 14)  # llegó un sábado


def test_dias_habiles_entre() -> None:
    assert dias_habiles_entre(VIERNES, date(2026, 12, 14)) == 1
    assert dias_habiles_entre(VIERNES, date(2026, 12, 13)) == 0
    assert dias_habiles_entre(date(2026, 12, 14), VIERNES) == -1


def test_estado_plazo() -> None:
    p = estado_plazo(VIERNES, 3, date(2026, 12, 14))
    assert p.vence == date(2026, 12, 16) and p.restantes == 2 and not p.vencido
    hoy = estado_plazo(VIERNES, 3, date(2026, 12, 16))
    assert hoy.restantes == 0 and not hoy.vencido
    tarde = estado_plazo(VIERNES, 3, date(2026, 12, 21))
    assert tarde.vencido and tarde.restantes == 3  # jueves, viernes y lunes de atraso


def test_parada_suma_los_plazos_cargados() -> None:
    assert plazo_de_la_parada([None, None]) is None
    assert plazo_de_la_parada([2, None, 3]) == 5


def test_validar_plazo() -> None:
    assert validar_plazo(None) is None and validar_plazo(10) == 10
    for malo in (0, -1, 366):
        with pytest.raises(ExpedienteInvalido):
            validar_plazo(malo)


def test_conservar_hasta() -> None:
    from municipal.modules.expedientes.domain.conservacion import conservar_hasta, validar_anios

    assert conservar_hasta(date(2026, 12, 11), 10) == date(2036, 12, 11)
    assert conservar_hasta(date(2028, 2, 29), 1) == date(2029, 2, 28)
    assert validar_anios(None) is None and validar_anios(5) == 5
    for malo in (0, 101):
        with pytest.raises(ExpedienteInvalido):
            validar_anios(malo)
