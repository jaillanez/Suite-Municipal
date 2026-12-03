"""Reglas de la recepción y el compromiso del gasto (etapa 9 del circuito del expediente de compra).

Sale del expediente real 8192-D-2026, después del decreto que autoriza el gasto:

1. Suministro (Recepción de Bienes) agrega el **remito conformado** de cada proveedor
   («Recibí conforme», con el número del remito, por ejemplo R 0001-00010287).
2. Compras pide la **factura** de cada proveedor y la agrega (en el expediente: facturas A y B de
   ARCA, con punto de venta, número, fecha, importe y CAE). El importe es lo autorizado por el
   decreto para ese proveedor.
3. Contaduría emite la **afectación presupuestaria: compromiso de gastos**, con número propio por
   año (en el expediente: n.º 3.300), que referencia la preventiva y el decreto e imputa
   definitivamente lo facturado por proveedor. Con eso el expediente queda listo para la orden de
   pago.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from municipal.shared.domain.dinero import formatear_pesos

from .reglas import GastoInvalido


class Etapa(StrEnum):
    """Qué falta después del decreto."""

    RECEPCION = "recepcion"
    FACTURAS = "facturas"
    COMPROMISO = "compromiso"
    COMPROMETIDO = "comprometido"


ETIQUETA_ETAPA: dict[Etapa, str] = {
    Etapa.RECEPCION: "Falta el remito conformado (Suministro)",
    Etapa.FACTURAS: "Faltan las facturas (Compras)",
    Etapa.COMPROMISO: "Falta el compromiso de gastos (Contaduría)",
    Etapa.COMPROMETIDO: "Gasto comprometido: listo para la orden de pago",
}

TIPOS_FACTURA = ("A", "B", "C")
LARGO_REMITO = 30
LARGO_OBSERVACIONES = 2000
_REMITO = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .\-/]*$")
_CAE = re.compile(r"^\d{14}$")


@dataclass(frozen=True, slots=True)
class EstadoProveedor:
    """Lo que hay de un proveedor adjudicado: si tiene remito y factura vigentes."""

    tiene_remito: bool
    tiene_factura: bool


def etapa_actual(proveedores: list[EstadoProveedor], hay_compromiso: bool) -> Etapa:
    if hay_compromiso:
        return Etapa.COMPROMETIDO
    if any(not p.tiene_remito for p in proveedores):
        return Etapa.RECEPCION
    if any(not p.tiene_factura for p in proveedores):
        return Etapa.FACTURAS
    return Etapa.COMPROMISO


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


def exigir_importe_autorizado(nombre: str, importe: Decimal, autorizado: Decimal) -> None:
    if importe != autorizado:
        raise GastoInvalido(
            f"La factura de {nombre} es por {formatear_pesos(importe)} y el decreto autoriza "
            f"{formatear_pesos(autorizado)}: tienen que coincidir."
        )
