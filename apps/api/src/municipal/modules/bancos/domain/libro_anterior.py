"""Lectura del libro banco que exporta a Excel el sistema que usa hoy Tesorería.

Columnas (tomadas de los libros reales de octubre de 2026): «Fecha Pago», «Tipo», «Comprob.»,
«Proveedor», «Exped», «Fec.Emision», «Debe», «Haber», «Fec.Concil.» e «imp.acred.». Del lado del
libro, **Debe es lo que entra** a la cuenta (por ejemplo, un depósito) y **Haber lo que sale**
(un pago, una comisión). La conciliación que hizo el sistema anterior («Fec.Concil.») no se usa:
la conciliación se hace en este sistema.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import (
    LARGO_COMPROBANTE,
    LARGO_CONCEPTO,
    BancoInvalido,
    Sentido,
    _normalizar,
    leer_fecha_celda,
    leer_saldo,
)

MAXIMO_FILAS = 5000
_ENTERO = re.compile(r"^(\d+)(\.0+)?$")
_COLUMNAS = {
    "fecha": "fecha pago",
    "tipo": "tipo",
    "comprobante": "comprob",
    "proveedor": "proveedor",
    "expediente": "exped",
    "debe": "debe",
    "haber": "haber",
}
_OBLIGATORIAS = ("fecha", "debe", "haber")


@dataclass(frozen=True, slots=True)
class MovimientoLeido:
    fila: int
    fecha: date
    sentido: Sentido
    importe: Decimal
    concepto: str
    comprobante: str


def es_comision_bancaria(concepto: str) -> bool:
    """Si el movimiento es de tipo «Comisiones Bancarias»: así carga ese sistema, juntas y con
    fecha posterior, las comisiones e IVA que el banco debita día por día."""
    return _normalizar(concepto).startswith("comisiones bancarias")


def _texto(valor: str) -> str:
    """Las celdas numéricas llegan como «10000864565.00»: los números enteros, sin decimales."""
    limpio = " ".join(valor.split())
    m = _ENTERO.match(limpio)
    return m.group(1) if m else limpio


def _indice(fila: list[str]) -> dict[str, int] | None:
    titulos = [_normalizar(t) for t in fila]
    indice = {clave: titulos.index(t) for clave, t in _COLUMNAS.items() if t in titulos}
    return indice if all(c in indice for c in _OBLIGATORIAS) else None


def leer_libro_anterior(filas: list[list[str]]) -> list[MovimientoLeido]:
    """Los movimientos del libro. Si una fila está mal, se informa cuál y no se carga nada."""
    encontrado = next(
        ((k, i) for k, fila in enumerate(filas[:20]) if (i := _indice(fila)) is not None), None
    )
    if encontrado is None:
        raise BancoInvalido(
            "No es el libro banco del sistema anterior: faltan las columnas «Fecha Pago», «Debe» "
            "y «Haber»."
        )
    k, indice = encontrado
    salida: list[MovimientoLeido] = []
    for n, fila in enumerate(filas[k + 1 :], start=k + 2):
        if not any(c.strip() for c in fila):
            continue

        def celda(clave: str, fila: list[str] = fila) -> str:
            i = indice.get(clave)
            return _texto(fila[i]) if i is not None and i < len(fila) else ""

        if celda("fecha") == "" and celda("debe") == "" and celda("haber") == "":
            continue
        try:
            fecha = leer_fecha_celda(celda("fecha"))
            debe = leer_saldo(celda("debe") or "0", "el Debe")
            haber = leer_saldo(celda("haber") or "0", "el Haber")
        except BancoInvalido as exc:
            raise BancoInvalido(f"Fila {n}: {exc}") from exc
        if debe < 0 or haber < 0 or (debe > 0) == (haber > 0):
            raise BancoInvalido(f"Fila {n}: tiene que tener importe en Debe o en Haber (uno solo).")
        partes = [celda("tipo"), celda("proveedor")]
        if celda("expediente"):
            partes.append(f"Exp. {celda('expediente')}")
        concepto = " · ".join(p for p in partes if p) or "Movimiento del libro anterior"
        salida.append(
            MovimientoLeido(
                fila=n,
                fecha=fecha,
                sentido=Sentido.INGRESO if debe > 0 else Sentido.EGRESO,
                importe=debe if debe > 0 else haber,
                concepto=concepto[:LARGO_CONCEPTO],
                comprobante=re.sub(r"[^0-9A-Za-z .\-/#]", "", celda("comprobante"))[
                    :LARGO_COMPROBANTE
                ].strip(),
            )
        )
        if len(salida) > MAXIMO_FILAS:
            raise BancoInvalido(f"El libro tiene más de {MAXIMO_FILAS} movimientos.")
    if not salida:
        raise BancoInvalido("El libro no tiene movimientos.")
    return salida
