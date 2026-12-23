"""Diferencias (libro − banco) que quedan al conciliar los cobros de un canal: reglas puras.

Una diferencia positiva dice que el libro tiene más que el banco. Se resuelve con otra
conciliación que la compensa: con algo suelto del banco o del libro, cruzándola con diferencias del
signo contrario, o pasándola al libro como movimiento. Lo que no se llega a explicar es el resto.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from enum import StrEnum

from municipal.modules.bancos.domain.reglas import BancoInvalido, Tipo
from municipal.shared.domain.dinero import formatear_pesos

CERO = Decimal("0.00")
LARGO_NOTA = 200


class Revision(StrEnum):
    CONCILIADA = "conciliada"
    CRUZADA = "cruzada"
    LIBRO = "libro"


ETIQUETA_REVISION: dict[Revision, str] = {
    Revision.CONCILIADA: "Conciliada con el banco o el libro",
    Revision.CRUZADA: "Cruzada con otras diferencias",
    Revision.LIBRO: "Pasada al libro",
}


class ClaseDiferencia(StrEnum):
    REVISAR = "revisar"
    COMISION = "comision"
    COMISIONES_BANCO = "comisiones_banco"
    RESTO = "resto"
    REPETIDO = "repetido"


ETIQUETA_CLASE: dict[ClaseDiferencia, str] = {
    ClaseDiferencia.REVISAR: "Diferencia para revisar",
    ClaseDiferencia.COMISION: "Comisión de la empresa",
    ClaseDiferencia.COMISIONES_BANCO: "Comisiones debitadas por el banco",
    ClaseDiferencia.RESTO: "Resto de una revisión",
    ClaseDiferencia.REPETIDO: "Cobro cargado dos veces",
}


def leer_nota(valor: str | None) -> str:
    nota = " ".join((valor or "").split())
    if len(nota) > LARGO_NOTA:
        raise BancoInvalido(f"La nota puede tener hasta {LARGO_NOTA} caracteres.")
    return nota


def resto_al_cruzar(diferencias: Iterable[Decimal]) -> Decimal:
    """Lo que queda al compensar diferencias entre sí: tiene que haber de los dos signos."""
    lista = list(diferencias)
    if not any(x > 0 for x in lista) or not any(x < 0 for x in lista):
        raise BancoInvalido(
            "Para cruzarlas entre sí marcá al menos una a favor del libro y una a favor del banco."
        )
    return sum(lista, CERO)


def resto_al_conciliar(diferencias: Iterable[Decimal], de_lo_suelto: Decimal) -> Decimal:
    """`de_lo_suelto`: libro − banco de lo que se elige para explicarlas."""
    total = sum(diferencias, CERO)
    resto = total + de_lo_suelto
    if abs(resto) >= abs(total):
        raise BancoInvalido(
            f"Lo que elegiste no explica la diferencia de {formatear_pesos(total)}: quedaría en "
            f"{formatear_pesos(resto)}."
        )
    return resto


def tipo_en_el_libro(diferencia: Decimal, comision: bool) -> Tipo:
    """Con qué movimiento se pasa al libro: si el libro tiene de más, sale; si le falta, entra."""
    if diferencia == 0:
        raise BancoInvalido(
            "Lo marcado suma cero: no hay nada para pasar al libro. Usá «Cruzar entre sí»."
        )
    if diferencia < 0:
        return Tipo.AJUSTE_INGRESO
    return Tipo.COMISION_RECAUDACION if comision else Tipo.AJUSTE_EGRESO
