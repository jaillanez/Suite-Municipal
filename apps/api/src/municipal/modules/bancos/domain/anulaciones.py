"""Anulaciones dentro del mismo libro.

El sistema anterior no borra un pago anulado: carga otro movimiento por el mismo importe, del lado
contrario, con «Anul.» en el concepto y el mismo expediente y comprobante. Ninguno de los dos pasa
por el banco: se concilian entre sí.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import _solo_digitos, mismo_comprobante

_ANULACION = re.compile(r"\banul(?:\.|aci[oó]n|ad[oa]|\b)", re.IGNORECASE)
_EXPEDIENTE = re.compile(r"\bExp\.\s*([0-9A-Za-z/\-]+)", re.IGNORECASE)
# Los cheques llevan delante un número de orden («10049683181» y «100049683181» son el cheque
# 49683181): se comparan las últimas cifras.
CIFRAS_CHEQUE = 8


@dataclass(frozen=True, slots=True)
class Asiento:
    """Un movimiento del libro sin conciliar."""

    id: object
    fecha: date
    importe: Decimal  # con signo
    concepto: str
    comprobante: str


def es_anulacion(concepto: str) -> bool:
    return bool(_ANULACION.search(concepto))


def expediente(concepto: str) -> str:
    hallado = _EXPEDIENTE.search(concepto)
    return hallado.group(1).upper() if hallado else ""


def _mismo_cheque(a: str, b: str) -> bool:
    da, db = _solo_digitos(a), _solo_digitos(b)
    return min(len(da), len(db)) >= CIFRAS_CHEQUE and da[-CIFRAS_CHEQUE:] == db[-CIFRAS_CHEQUE:]


def aparear_anulaciones(movimientos: Iterable[Asiento]) -> list[tuple[object, object]]:
    """Pares (anulado, anulación): «Anul.» en el concepto, mismo importe del lado contrario y mismo
    expediente. Si el expediente tiene varios pagos iguales, decide el comprobante; si no alcanza
    para saber cuál es, no se propone."""
    lista = list(movimientos)
    originales: dict[tuple[Decimal, str], list[Asiento]] = {}
    for m in lista:
        if not es_anulacion(m.concepto) and (e := expediente(m.concepto)):
            originales.setdefault((m.importe, e), []).append(m)
    pendientes = [m for m in lista if es_anulacion(m.concepto) and expediente(m.concepto)]
    usados: set[object] = set()
    pares: list[tuple[object, object]] = []
    # Primero los que coinciden en el comprobante; el que queda solo se decide después.
    for criterio in (mismo_comprobante, _mismo_cheque, None):
        resto = []
        for a in pendientes:
            candidatos = [
                m
                for m in originales.get((-a.importe, expediente(a.concepto)), [])
                if m.id not in usados
                and (criterio is None or criterio(m.comprobante, a.comprobante))
            ]
            if len(candidatos) != 1:
                resto.append(a)
                continue
            usados.add(candidatos[0].id)
            pares.append((candidatos[0].id, a.id))
        pendientes = resto
    return pares
