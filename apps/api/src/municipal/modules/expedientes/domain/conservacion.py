"""Plazo de conservación de los expedientes archivados.

Cada tipo de trámite (y los expedientes sin tipo) puede tener cuántos años se guarda el
expediente después de archivado. El sistema solo informa hasta cuándo conservarlo y cuáles ya
cumplieron el plazo: nunca borra nada. Los años no vienen cargados: los define el municipio.
"""

from __future__ import annotations

from datetime import date

from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido

ANIOS_MAXIMOS = 100


def validar_anios(anios: int | None) -> int | None:
    if anios is None:
        return None
    if anios < 1 or anios > ANIOS_MAXIMOS:
        raise ExpedienteInvalido(
            f"El plazo de conservación tiene que ser de 1 a {ANIOS_MAXIMOS} años, o quedar vacío."
        )
    return anios


def conservar_hasta(archivado: date, anios: int) -> date:
    """Mismo día y mes, `anios` después. Un 29 de febrero pasa al 28 si el año no es bisiesto."""
    try:
        return archivado.replace(year=archivado.year + anios)
    except ValueError:
        return archivado.replace(year=archivado.year + anios, day=28)
