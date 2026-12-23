"""Conciliaciones que no son «un renglón del banco contra un movimiento del libro»."""

from __future__ import annotations

from enum import StrEnum


class Especie(StrEnum):
    # Un movimiento del libro y su anulación, sin nada del banco.
    ANULACION = "anulacion"
    # Un cobro del libro armado con varios depósitos, quizás de distintos períodos.
    COBRO = "cobro"
    # Un cobro del libro cargado dos veces: su importe queda en Diferencias.
    REPETIDO = "repetido"
