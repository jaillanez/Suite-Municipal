"""Reglas de la recepción y el compromiso del gasto (etapa 9 del circuito del expediente de compra).

Sale del expediente real 8192-D-2026, después del decreto que autoriza el gasto, más la orden de
compra y las entregas en partes (ver `orden_compra.py`):

1. Compras hace la **orden de compra** de cada proveedor.
2. Suministro (Recepción de Bienes) agrega el **remito conformado** de cada entrega
   («Recibí conforme», con el número del remito, por ejemplo R 0001-00010287).
3. Compras agrega la **factura** (en el expediente: facturas A y B de ARCA, con punto de venta,
   número, fecha, importe y CAE). Cubre una o más entregas y coincide con lo recibido.
4. Contaduría emite la **afectación presupuestaria: compromiso de gastos**, con número propio por
   año (en el expediente: n.º 3.300), que referencia la preventiva y el decreto e imputa
   definitivamente lo facturado. Con eso queda listo para la orden de pago. Si la compra se entrega
   en partes, hay un compromiso por cada tanda facturada: no se espera a que llegue todo.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from .reglas import GastoInvalido


class Etapa(StrEnum):
    """Qué falta después del decreto."""

    ORDEN_COMPRA = "orden_compra"
    RECEPCION = "recepcion"
    FACTURAS = "facturas"
    COMPROMISO = "compromiso"
    COMPROMETIDO = "comprometido"
    SIN_ENTREGAS = "sin_entregas"


ETIQUETA_ETAPA: dict[Etapa, str] = {
    Etapa.ORDEN_COMPRA: "Falta la orden de compra (Compras)",
    Etapa.RECEPCION: "Faltan entregas (Suministro)",
    Etapa.FACTURAS: "Faltan las facturas (Compras)",
    Etapa.COMPROMISO: "Falta el compromiso de gastos (Contaduría)",
    Etapa.COMPROMETIDO: "Gasto comprometido: listo para la orden de pago",
    Etapa.SIN_ENTREGAS: "Las órdenes de compra se cerraron sin entregas",
}

TIPOS_FACTURA = ("A", "B", "C")
LARGO_REMITO = 30
LARGO_OBSERVACIONES = 2000
_REMITO = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .\-/]*$")
_CAE = re.compile(r"^\d{14}$")


@dataclass(frozen=True, slots=True)
class EstadoProveedor:
    """Cómo viene la orden de compra de un proveedor adjudicado."""

    tiene_orden: bool
    falta_recibir: bool = True
    sin_facturar: bool = False  # hay entregas sin factura
    sin_comprometer: bool = False  # hay facturas sin compromiso


def etapa_actual(proveedores: list[EstadoProveedor], hay_compromiso: bool) -> Etapa:
    """Lo primero que falta. Lo ya facturado se compromete y se paga sin esperar el resto."""
    if any(not p.tiene_orden for p in proveedores):
        return Etapa.ORDEN_COMPRA
    if any(p.sin_comprometer for p in proveedores):
        return Etapa.COMPROMISO
    if any(p.sin_facturar for p in proveedores):
        return Etapa.FACTURAS
    if any(p.falta_recibir for p in proveedores):
        return Etapa.RECEPCION
    return Etapa.COMPROMETIDO if hay_compromiso else Etapa.SIN_ENTREGAS


def validar_numero_remito(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if not limpio:
        raise GastoInvalido("Escribí el número del remito (por ejemplo, 0001-00010287).")
    if len(limpio) > LARGO_REMITO or not _REMITO.match(limpio):
        raise GastoInvalido(
            "El número del remito va con números, letras y guiones (por ejemplo, 0001-00010287)."
        )
    return limpio


def validar_observaciones(valor: str | None) -> str:
    limpio = (valor or "").strip()
    if len(limpio) > LARGO_OBSERVACIONES:
        raise GastoInvalido(
            f"Las observaciones no pueden superar {LARGO_OBSERVACIONES} caracteres."
        )
    return limpio


def validar_tipo_factura(valor: str | None) -> str:
    tipo = (valor or "").strip().upper()
    if tipo not in TIPOS_FACTURA:
        raise GastoInvalido("Elegí el tipo de factura: A, B o C.")
    return tipo


def validar_punto_venta(valor: int) -> int:
    if isinstance(valor, bool) or not 1 <= valor <= 99_999:
        raise GastoInvalido("El punto de venta va de 1 a 99999 (por ejemplo, 00003).")
    return valor


def validar_numero_factura(valor: int) -> int:
    if isinstance(valor, bool) or not 1 <= valor <= 99_999_999:
        raise GastoInvalido("El número de factura va de 1 a 99999999 (por ejemplo, 00001509).")
    return valor


def validar_cae(valor: str | None) -> str:
    """El CAE de una factura electrónica tiene 14 dígitos. Vacío si la factura no lo trae."""
    limpio = (valor or "").replace(" ", "").strip()
    if limpio and not _CAE.match(limpio):
        raise GastoInvalido("El CAE tiene 14 números (por ejemplo, 86485234153348).")
    return limpio


def comprobante(tipo: str, punto_venta: int, numero: int) -> str:
    """`B`, 3, 1509 → «Factura B 00003-00001509», como la imprime ARCA."""
    return f"Factura {tipo} {punto_venta:05d}-{numero:08d}"
