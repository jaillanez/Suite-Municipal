"""Reglas de la orden de compra y de sus entregas.

El decreto autoriza el gasto; la **orden de compra** es el papel que recibe cada proveedor, con sus
renglones y precios adjudicados. Se cumple de una vez o en partes:

- **por entrega**: Suministro recibe renglón por renglón; lo rechazado no cuenta como recibido y
  sigue pendiente;
- **mensual** (un alquiler, una limpieza): la orden tiene un vencimiento por mes y cada mes se
  conforma, se factura y se paga la parte que toca.

Cada factura cubre una o más entregas y tiene que coincidir, renglón por renglón, con lo recibido
y con el precio de la orden. Así nunca se paga más de lo que autoriza el decreto.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

from municipal.shared.domain.dinero import formatear_pesos, importe

from .reglas import GastoInvalido

CERO = Decimal("0")
_MILESIMO = Decimal("0.001")
_CENTAVO = Decimal("0.01")
CUOTAS_MINIMAS, CUOTAS_MAXIMAS = 2, 60
LARGO_CONDICION = 200


class Modalidad(StrEnum):
    ENTREGA = "entrega"
    MENSUAL = "mensual"


ETIQUETA_MODALIDAD: dict[Modalidad, str] = {
    Modalidad.ENTREGA: "Se entrega (en una o varias veces)",
    Modalidad.MENSUAL: "Servicio mensual",
}


@dataclass(frozen=True, slots=True)
class Renglon:
    """Un renglón de la orden con lo que ya se recibió y se facturó."""

    orden: int
    descripcion: str
    unidad: str
    cantidad: Decimal
    precio: Decimal
    importe: Decimal
    recibida: Decimal = CERO
    facturada: Decimal = CERO
    importe_facturado: Decimal = CERO

    @property
    def pendiente(self) -> Decimal:
        return self.cantidad - self.recibida


@dataclass(frozen=True, slots=True)
class Recibido:
    cantidad: Decimal
    rechazada: Decimal = CERO
    motivo: str = ""


@dataclass(frozen=True, slots=True)
class Facturado:
    cantidad: Decimal
    precio: Decimal


def cantidad_texto(valor: Decimal) -> str:
    """`50.000` → «50», `2.500` → «2,5», `1500.000` → «1.500»."""
    return f"{valor.normalize():,f}".translate(str.maketrans(",.", ".,"))


_MILES = re.compile(r"^\d{1,3}(\.\d{3})+$")


def _leer(valor: str | Decimal, que: str, decimales: Decimal, cuantos: int) -> Decimal:
    limpio = str(valor).strip().replace(" ", "").replace("$", "")
    if "," in limpio:
        limpio = limpio.replace(".", "").replace(",", ".")
    elif isinstance(valor, str) and _MILES.match(limpio):
        limpio = limpio.replace(".", "")  # «1.500» es mil quinientos, como en los presupuestos
    try:
        n = Decimal(limpio or "0")
    except InvalidOperation as exc:
        raise GastoInvalido(f"{que} no es un número válido.") from exc
    if not n.is_finite() or n < 0 or n > Decimal("99999999999"):
        raise GastoInvalido(f"{que} no es un número válido.")
    if n != n.quantize(decimales):
        raise GastoInvalido(f"{que} admite hasta {cuantos} decimales.")
    return n.quantize(decimales)


def leer_cantidad(valor: str | Decimal, que: str) -> Decimal:
    """Cantidad recibida o facturada: puede ser cero, hasta 3 decimales."""
    return _leer(valor, f"La cantidad de {que}", _MILESIMO, 3)


def leer_precio(valor: str | Decimal, que: str) -> Decimal:
    return _leer(valor, f"El precio de {que}", Decimal("0.0001"), 4)


def validar_condicion(valor: str | None, que: str) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_CONDICION:
        raise GastoInvalido(f"{que} no puede superar {LARGO_CONDICION} caracteres.")
    return limpio


# --- Servicios mensuales ------------------------------------------------------------------------


def cronograma(primero: date, cuotas: int) -> list[date]:
    """Un vencimiento por mes, el mismo día (o el último del mes si ese día no existe)."""
    if isinstance(cuotas, bool) or not CUOTAS_MINIMAS <= cuotas <= CUOTAS_MAXIMAS:
        raise GastoInvalido(f"Los meses van de {CUOTAS_MINIMAS} a {CUOTAS_MAXIMAS}.")
    fechas = []
    for i in range(cuotas):
        meses = primero.month - 1 + i
        anio, mes = primero.year + meses // 12, meses % 12 + 1
        fechas.append(date(anio, mes, min(primero.day, calendar.monthrange(anio, mes)[1])))
    return fechas


def por_mes(cantidad: Decimal, cuotas: int, descripcion: str) -> Decimal:
    """Lo que toca por mes de un renglón. Tiene que dar justo, para que cada mes valga lo mismo."""
    parte = (cantidad / cuotas).quantize(_MILESIMO)
    if parte <= 0 or parte * cuotas != cantidad:
        raise GastoInvalido(
            f"«{descripcion}» tiene cantidad {cantidad_texto(cantidad)} y no se puede repartir en "
            f"{cuotas} meses iguales. Un servicio mensual se pide en meses: por ejemplo, un "
            "alquiler anual es cantidad 12, unidad Mes."
        )
    return parte


# --- Entregas -----------------------------------------------------------------------------------


def validar_entrega[C](
    renglones: Mapping[C, Renglon], recibido: Mapping[C, Recibido]
) -> dict[C, Recibido]:
    """Lo recibido no pasa de lo pendiente. Lo rechazado lleva motivo y sigue pendiente. Devuelve
    solo los renglones que traen algo."""
    salida: dict[C, Recibido] = {}
    for clave, r in recibido.items():
        if clave not in renglones:
            raise GastoInvalido("La entrega tiene un renglón que no es de esta orden de compra.")
        if r.cantidad == 0 and r.rechazada == 0:
            continue
        renglon = renglones[clave]
        nombre = f"«{renglon.descripcion}»"
        if r.cantidad + r.rechazada > renglon.pendiente:
            raise GastoInvalido(
                f"De {nombre} faltan {cantidad_texto(renglon.pendiente)} {renglon.unidad} y "
                f"cargaste {cantidad_texto(r.cantidad + r.rechazada)}: no se puede recibir más de "
                "lo que dice la orden."
            )
        motivo = " ".join(r.motivo.split())
        if r.rechazada > 0 and len(motivo) < 3:
            raise GastoInvalido(f"Escribí por qué se rechaza {nombre} (por ejemplo, vencido).")
        if len(motivo) > 500:
            raise GastoInvalido("El motivo del rechazo no puede superar 500 caracteres.")
        salida[clave] = Recibido(r.cantidad, r.rechazada, motivo if r.rechazada > 0 else "")
    if not any(r.cantidad > 0 for r in salida.values()):
        raise GastoInvalido(
            "Cargá cuánto se recibió conforme de al menos un renglón. Si se rechazó todo, no hay "
            "remito conformado."
        )
    return salida


def importe_entregado(r: Renglon, cantidad: Decimal) -> Decimal:
    """Lo que vale una parte de un renglón. La parte que lo completa se lleva los centavos de
    redondeo: las facturas suman justo lo autorizado."""
    resto = r.importe - r.importe_facturado
    if r.facturada + cantidad >= r.cantidad:
        return importe(resto)
    parte = (cantidad * r.precio).quantize(_CENTAVO, rounding=ROUND_HALF_UP)
    return importe(min(parte, resto))


def controlar_factura[C](
    renglones: Mapping[C, Renglon],
    recibido: Mapping[C, Decimal],
    facturado: Mapping[C, Facturado],
    total: Decimal,
) -> dict[C, Decimal]:
    """Compara la factura con la orden (precio) y con las entregas que cubre (cantidad). Si algo no
    coincide, dice qué renglones están mal. Devuelve el importe de cada renglón."""
    problemas: list[str] = []
    importes: dict[C, Decimal] = {}
    for clave, f in facturado.items():
        if clave not in renglones:
            raise GastoInvalido("La factura tiene un renglón que no es de esta orden de compra.")
        if f.cantidad > 0 and clave not in recibido:
            r = renglones[clave]
            problemas.append(
                f"«{r.descripcion}»: se factura {cantidad_texto(f.cantidad)} y no está en las "
                "entregas elegidas"
            )
    for clave, cantidad in recibido.items():
        r = renglones[clave]
        f = facturado.get(clave, Facturado(CERO, r.precio))
        if f.cantidad != cantidad:
            problemas.append(
                f"«{r.descripcion}»: se factura {cantidad_texto(f.cantidad)} {r.unidad} y se "
                f"recibió {cantidad_texto(cantidad)}"
            )
        if f.cantidad > 0 and f.precio != r.precio:
            problemas.append(
                f"«{r.descripcion}»: se factura a $ {cantidad_texto(f.precio)} y la orden dice "
                f"$ {cantidad_texto(r.precio)}"
            )
        importes[clave] = importe_entregado(r, cantidad)
    if problemas:
        raise GastoInvalido("La factura no coincide. " + "; ".join(problemas) + ".")
    esperado = sum(importes.values(), Decimal("0.00"))
    if total != esperado:
        raise GastoInvalido(
            f"La factura es por {formatear_pesos(total)} y lo recibido vale "
            f"{formatear_pesos(esperado)}: tienen que coincidir."
        )
    return importes


# --- En qué está la orden -----------------------------------------------------------------------


class EstadoOrden(StrEnum):
    PENDIENTE = "pendiente"
    PARCIAL = "parcial"
    COMPLETA = "completa"
    CERRADA = "cerrada"  # terminó con lo entregado: el resto no se espera más


ETIQUETA_ORDEN: dict[EstadoOrden, str] = {
    EstadoOrden.PENDIENTE: "Sin entregas",
    EstadoOrden.PARCIAL: "Entregada en parte",
    EstadoOrden.COMPLETA: "Entregada",
    EstadoOrden.CERRADA: "Cerrada con lo entregado",
}


def estado_orden(cerrada: bool, renglones: Sequence[Renglon]) -> EstadoOrden:
    if all(r.pendiente <= 0 for r in renglones):
        return EstadoOrden.COMPLETA
    if cerrada:
        return EstadoOrden.CERRADA
    if any(r.recibida > 0 for r in renglones):
        return EstadoOrden.PARCIAL
    return EstadoOrden.PENDIENTE
