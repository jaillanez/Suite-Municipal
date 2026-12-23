"""Cobros del libro que se arman con varios depósitos del banco (tomado de las liquidaciones de
Plus Pago y de los libros reales de 2026).

La empresa de cobro liquida cada **día de cobranza** en partes: lo pagado con débito o DEBIN entra
al banco a los dos días y lo pagado con crédito, cerca de un mes después. El libro del sistema
anterior carga el día entero, junto, cuando entra la última parte. Por eso un cobro de enero se arma
con un depósito de enero y otro de diciembre, y ninguno de los dos «está en el libro» por separado.

Se propone un armado solo si es el único posible con los depósitos que quedan sueltos.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations

CERO = Decimal("0.00")
# Días entre el último depósito y la fecha del libro (el libro puede ir unos días antes).
DESDE_CIERRE, HASTA_CIERRE = -3, 10
# Días entre el depósito de débito y el de crédito del mismo día de cobranza.
DESDE_PARTES, HASTA_PARTES = 20, 33
DIAS_ATRAS = HASTA_CIERRE + HASTA_PARTES
# Depósitos de un mismo día que se combinan: los más grandes, hasta `PARTES_POR_DIA` a la vez.
LOTES_POR_DIA = 9
PARTES_POR_DIA = 5


@dataclass(frozen=True, slots=True)
class Deposito:
    id: object
    fecha: date
    importe: Decimal


@dataclass(frozen=True, slots=True)
class Cobro:
    id: object
    fecha: date
    importe: Decimal


@dataclass(frozen=True, slots=True)
class Armado:
    cobro: object
    depositos: tuple[object, ...]  # del más viejo al más nuevo
    diferencia: Decimal  # libro − banco: los centavos que perdió el archivo del libro


def margen_del_libro(importe: Decimal) -> Decimal:
    """Cuánto puede diferir del banco un importe del libro por cómo se exportó.

    El sistema anterior exporta parte de los importes grandes con ocho cifras: 1.944.461,26 llega
    como 1.944.461,20. Solo hay margen si el importe se ve recortado así (desde un millón, sin
    centavos sueltos; desde diez millones, sin decimales); con los centavos completos tiene que
    coincidir justo."""
    if importe < 1_000_000:
        return CERO
    unidad = Decimal("0.1") if importe < 10_000_000 else Decimal("1")
    if importe % unidad != 0:
        return CERO
    # La mitad del salto entre dos números de precisión simple, más la mitad de la última cifra.
    salto = Decimal(2) ** (math.floor(math.log2(float(importe))) - 24)
    return (salto + unidad / 2).quantize(Decimal("0.01")) + Decimal("0.01")


@dataclass(frozen=True, slots=True)
class _Suma:
    total: Decimal
    partes: tuple[Deposito, ...]


def _sumas(depositos: list[Deposito]) -> list[_Suma]:
    mayores = sorted(depositos, key=lambda d: (-d.importe, str(d.id)))[:LOTES_POR_DIA]
    salida = [
        _Suma(sum((d.importe for d in c), CERO), c)
        for n in range(1, min(PARTES_POR_DIA, len(mayores)) + 1)
        for c in combinations(mayores, n)
    ]
    return sorted(salida, key=lambda s: s.total)


class _Buscador:
    def __init__(self, depositos: Iterable[Deposito]) -> None:
        por_dia: dict[date, list[Deposito]] = {}
        for d in depositos:
            por_dia.setdefault(d.fecha, []).append(d)
        self.dias = {f: _sumas(ds) for f, ds in por_dia.items()}
        self.totales = {f: [s.total for s in ss] for f, ss in self.dias.items()}

    def armados(self, c: Cobro) -> list[tuple[Deposito, ...]]:
        """Todas las combinaciones posibles, sin mirar qué depósitos se usaron."""
        margen = margen_del_libro(c.importe)
        salida = []
        for dias in range(DESDE_CIERRE, HASTA_CIERRE + 1):
            cierre = c.fecha - timedelta(days=dias)
            for s in self.dias.get(cierre, []):
                if s.total >= c.importe:
                    break
                falta = c.importe - s.total
                for antes in range(DESDE_PARTES, HASTA_PARTES + 1):
                    dia = cierre - timedelta(days=antes)
                    totales = self.totales.get(dia)
                    if totales is None:
                        continue
                    a = bisect_left(totales, falta - margen)
                    b = bisect_right(totales, falta + margen)
                    salida += [x.partes + s.partes for x in self.dias[dia][a:b]]
        return salida


def armar_cobros(depositos: Iterable[Deposito], cobros: Iterable[Cobro]) -> list[Armado]:
    """Los cobros que se arman de una sola manera. Se empieza por los más simples (menos partes) y
    se repite: cada armado deja menos depósitos sueltos y puede aclarar otros.

    Si dos cobros piden los mismos depósitos (por ejemplo, uno cargado dos veces), se arma el que
    viene primero en `cobros` y el otro queda sin armar."""
    buscador = _Buscador(depositos)
    posibles = [(c, x) for c in cobros if (x := buscador.armados(c))]
    usados: set[object] = set()
    salida = []
    for tope in (2, 4, 6, 2 * PARTES_POR_DIA):
        while True:
            hechos = set()
            for c, opciones in posibles:
                libres = [
                    x for x in opciones if len(x) <= tope and not any(d.id in usados for d in x)
                ]
                if len(libres) != 1:
                    continue
                partes = libres[0]
                usados.update(d.id for d in partes)
                hechos.add(c.id)
                total = sum((d.importe for d in partes), CERO)
                salida.append(Armado(c.id, tuple(d.id for d in partes), c.importe - total))
            if not hechos:
                break
            posibles = [(c, x) for c, x in posibles if c.id not in hechos]
    return salida
