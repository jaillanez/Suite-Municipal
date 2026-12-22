"""Pedido de precios: hasta cuándo se recibe, quién contestó y qué se avisa.

Los precios que carga el proveedor con su enlace quedan cerrados (nadie los ve) hasta que vence el
plazo. Por eso el plazo no se acorta ni se reabre una vez que hay presupuestos cerrados.
Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from municipal.shared.domain.tiempo import formatear_fecha

from .reglas import CompraInvalida

LARGO_CONDICIONES = 2000
LARGO_CONDICION_PRESUPUESTO = 200
LARGO_NO_COTIZA = 500
PLAZO_MAXIMO = timedelta(days=365)  # tope técnico: evita un año mal escrito


class Origen(StrEnum):
    COMPRAS = "compras"  # lo cargó Compras desde el papel
    PROVEEDOR = "proveedor"  # lo cargó el proveedor con su enlace


class Respuesta(StrEnum):
    ESPERANDO = "esperando"
    COTIZO = "cotizo"
    NO_COTIZA = "no_cotiza"
    SIN_RESPUESTA = "sin_respuesta"


ETIQUETA_RESPUESTA: dict[Respuesta, str] = {
    Respuesta.ESPERANDO: "Esperando respuesta",
    Respuesta.COTIZO: "Presentó presupuesto",
    Respuesta.NO_COTIZA: "Avisó que no cotiza",
    Respuesta.SIN_RESPUESTA: "No contestó",
}


def respuesta(*, hay_presupuesto: bool, no_cotiza: bool, abierta: bool) -> Respuesta:
    if hay_presupuesto:
        return Respuesta.COTIZO
    if no_cotiza:
        return Respuesta.NO_COTIZA
    return Respuesta.ESPERANDO if abierta else Respuesta.SIN_RESPUESTA


def validar_cierre(
    nuevo: datetime, *, actual: datetime | None, ahora: datetime, hay_cerrados: bool
) -> datetime:
    """`hay_cerrados`: algún proveedor ya mandó precios con su enlace (aunque después se quiten)."""
    if hay_cerrados and actual is not None:
        if actual <= ahora:
            raise CompraInvalida(
                "El plazo ya venció y los precios quedaron a la vista: no se puede volver a abrir. "
                "Lo que llegue ahora lo carga Compras con «Cargar presupuesto»."
            )
        if nuevo < actual:
            raise CompraInvalida(
                "Ya hay presupuestos cerrados: el plazo se puede extender, pero no acortar."
            )
    if nuevo <= ahora:
        raise CompraInvalida("El plazo para recibir presupuestos tiene que ser posterior a ahora.")
    if nuevo > ahora + PLAZO_MAXIMO:
        raise CompraInvalida("El plazo no puede superar un año: revisá la fecha.")
    return nuevo


@dataclass(frozen=True, slots=True)
class Condiciones:
    """Lo que dice el presupuesto además de los precios. Todo opcional."""

    valido_hasta: date | None = None
    plazo_entrega: str = ""
    forma_pago: str = ""


def validar_condiciones(c: Condiciones, fecha: date) -> Condiciones:
    if c.valido_hasta is not None and c.valido_hasta < fecha:
        raise CompraInvalida(
            "La validez del presupuesto no puede ser anterior a la fecha del presupuesto."
        )
    textos = []
    for valor, nombre in (
        (c.plazo_entrega, "El plazo de entrega"),
        (c.forma_pago, "La forma de pago"),
    ):
        limpio = " ".join(valor.split())
        if len(limpio) > LARGO_CONDICION_PRESUPUESTO:
            raise CompraInvalida(f"{nombre} admite hasta {LARGO_CONDICION_PRESUPUESTO} caracteres.")
        textos.append(limpio)
    return Condiciones(c.valido_hasta, textos[0], textos[1])


def aviso_validez(valido_hasta: date | None, hoy: date) -> str | None:
    if valido_hasta is None or valido_hasta >= hoy:
        return None
    return f"El presupuesto venció el {formatear_fecha(valido_hasta)}."


def aviso_papel(nombre: str, vencimiento: date) -> str:
    return f"Papel vencido: {nombre} ({formatear_fecha(vencimiento)})."
