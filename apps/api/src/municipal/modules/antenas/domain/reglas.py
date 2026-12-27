"""Reglas de las antenas: qué importe le toca a cada estructura, intereses y planes de pago.

Los importes y las tasas salen de los valores vigentes de la OTA (módulo `rentas`): acá no hay
ninguno fijo. Lo que la OTA 2027 no resuelve es un criterio que se elige en Configuración.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from municipal.shared.domain.dinero import importe

CIEN = Decimal(100)
DIAS_DEL_ANIO = 365
CERO = Decimal("0.00")


class AntenaInvalida(ValueError):
    """Dato o paso que no corresponde. El mensaje es para el usuario."""


class Tipo(StrEnum):
    TORRE = "torre"
    MONOPOSTE = "monoposte"
    MASTIL = "mastil"
    VINCULO = "vinculo"
    MICRO = "micro"


class Lugar(StrEnum):
    TERRENO = "terreno"
    AZOTEA = "azotea"
    AZOTEA_VIVIENDA = "azotea_vivienda"
    POSTE = "poste"


class Estado(StrEnum):
    EN_TRAMITE = "en_tramite"
    HABILITADA = "habilitada"
    BAJA = "baja"


class TipoCargo(StrEnum):
    HABILITACION = "habilitacion"
    OBRA = "obra"
    ANUAL = "anual"
    ANTERIOR = "anterior"  # deuda de antes de 1908, cargada con su importe
    SALDO_PLAN = "saldo_plan"  # lo que quedó sin pagar de un plan dado de baja


# Se pagan antes de habilitar: no son una deuda vencida, así que no llevan mora ni plan.
CARGOS_PREVIOS = frozenset({TipoCargo.HABILITACION, TipoCargo.OBRA})


class EstadoCargo(StrEnum):
    ANULADO = "anulado"
    PAGADO = "pagado"
    EN_PLAN = "en_plan"
    VENCIDO = "vencido"
    PENDIENTE = "pendiente"


class SistemaInteres(StrEnum):
    SOBRE_SALDO = "sobre_saldo"  # cuota fija; el interés se calcula sobre lo que falta pagar
    DIRECTO = "directo"  # el interés se calcula una vez sobre toda la deuda


class Modalidad(StrEnum):
    CONTADO = "contado"
    NORMAL = "normal"


ETIQUETA_TIPO = {
    Tipo.TORRE: "Torre",
    Tipo.MONOPOSTE: "Monoposte",
    Tipo.MASTIL: "Mástil",
    Tipo.VINCULO: "Vínculo o celda de pedestales",
    Tipo.MICRO: "Microtransceptores (WICAP o similares)",
}
ETIQUETA_LUGAR = {
    Lugar.TERRENO: "Sobre terreno",
    Lugar.AZOTEA: "En azotea (no vivienda)",
    Lugar.AZOTEA_VIVIENDA: "En azotea de una vivienda",
    Lugar.POSTE: "Sobre postes",
}
ETIQUETA_CARGO = {
    TipoCargo.HABILITACION: "Habilitación y registro",
    TipoCargo.OBRA: "Derecho de construcción",
    TipoCargo.ANUAL: "Inspección anual",
    TipoCargo.ANTERIOR: "Deuda anterior",
    TipoCargo.SALDO_PLAN: "Saldo de un plan",
}

HAB = {
    Tipo.TORRE: "antena:hab_torre",
    Tipo.MONOPOSTE: "antena:hab_torre",
    Tipo.MASTIL: "antena:hab_torre",
    Tipo.VINCULO: "antena:hab_vinculo",
    Tipo.MICRO: "antena:hab_red",
}
OBRA = "obra:antena"
# Los que se pueden elegir para los casos que la OTA no prevé.
ANUALES = (
    "antena:anual_torre",
    "antena:anual_azotea_mas",
    "antena:anual_azotea",
    "antena:anual_vinculo",
)

_CUIT = re.compile(r"^\d{11}$")
_PESOS_CUIT = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


def validar_cuit(texto: str) -> str:
    limpio = re.sub(r"[\s.\-]", "", texto)
    if not _CUIT.match(limpio):
        raise AntenaInvalida("El CUIT lleva 11 números.")
    resto = 11 - sum(int(a) * b for a, b in zip(limpio, _PESOS_CUIT, strict=False)) % 11
    if {11: 0, 10: 9}.get(resto, resto) != int(limpio[-1]):
        raise AntenaInvalida("Ese CUIT no existe. Revisá los números.")
    return limpio


def formatear_cuit(cuit: str) -> str:
    return f"{cuit[:2]}-{cuit[2:10]}-{cuit[10:]}"


def validar_nomenclatura(texto: str) -> str:
    limpio = re.sub(r"[\s.\-/]", "", texto)
    if limpio and not (limpio.isascii() and limpio.isdigit() and len(limpio) in (12, 15)):
        raise AntenaInvalida("La nomenclatura catastral lleva 12 o 15 números.")
    return limpio


def validar_estructura(
    tipo: Tipo | None, lugar: Lugar | None, altura: Decimal | None, equipos: int | None
) -> None:
    """Lo que no se sabe (`None`) se puede completar después: sin eso no se liquida."""
    if altura is not None and altura <= 0:
        raise AntenaInvalida("La altura tiene que ser mayor que cero.")
    if tipo is Tipo.MICRO:
        if lugar is not Lugar.POSTE:
            raise AntenaInvalida("Los microtransceptores van sobre postes.")
        if not equipos or equipos < 1:
            raise AntenaInvalida("Escribí cuántos equipos tiene la red: se cobra por cada uno.")
        return
    if equipos is not None:
        raise AntenaInvalida("La cantidad de equipos es solo para microtransceptores.")
    if lugar is Lugar.POSTE:
        raise AntenaInvalida("Sobre postes van solo los microtransceptores.")


def que_falta(tipo: Tipo | None, lugar: Lugar | None, altura: Decimal | None) -> str:
    """Lo que hay que completar para saber cuánto paga por año. Vacío: está todo."""
    if tipo is None:
        return "Falta el tipo de estructura."
    if tipo in (Tipo.MICRO, Tipo.VINCULO):
        return ""
    if lugar is None:
        return "Falta saber si está sobre terreno o en una azotea."
    if lugar is Lugar.AZOTEA and tipo is not Tipo.TORRE and altura is None:
        return "Falta la altura."
    return ""


@dataclass(frozen=True, slots=True)
class Criterios:
    """Lo que la OTA 2027 deja abierto. Vacío: sin definir, no se liquida."""

    altura_corte: Decimal
    torre_azotea: str
    azotea_vivienda: str


def concepto_anual(
    tipo: Tipo | None, lugar: Lugar | None, altura: Decimal | None, c: Criterios
) -> str:
    """El valor de la OTA que le toca por la inspección de cada año (art. 41, punto 5)."""
    if falta := que_falta(tipo, lugar, altura):
        raise AntenaInvalida(f"{falta} De eso depende el importe.")
    if tipo is Tipo.MICRO:
        return "antena:anual_micro"
    if tipo is Tipo.VINCULO:
        return "antena:anual_vinculo"
    if lugar is Lugar.TERRENO:
        return "antena:anual_torre"
    if lugar is Lugar.AZOTEA_VIVIENDA:
        if not c.azotea_vivienda:
            raise AntenaInvalida(
                "La ordenanza no fija cuánto paga una antena en la azotea de una vivienda. "
                "Elegilo en Configuración."
            )
        return c.azotea_vivienda
    if tipo is Tipo.TORRE:
        if not c.torre_azotea:
            raise AntenaInvalida(
                "La ordenanza no fija cuánto paga una torre en azotea. Elegilo en Configuración."
            )
        return c.torre_azotea
    mas_alta = altura is not None and altura > c.altura_corte
    return "antena:anual_azotea_mas" if mas_alta else "antena:anual_azotea"


def interes(capital: Decimal, tasa_anual: Decimal, desde: date, hasta: date) -> Decimal:
    """Interés simple por día corrido (art. 5: «en forma diaria proporcional»)."""
    dias = max(0, (hasta - desde).days)
    bruto = capital * tasa_anual / CIEN * dias / DIAS_DEL_ANIO
    return importe(bruto.quantize(Decimal("0.01"), ROUND_HALF_UP))


def sumar_meses(dia: date, meses: int) -> date:
    """El mismo día de otro mes; si no existe (31 de abril), el último."""
    n = dia.year * 12 + dia.month - 1 + meses
    anio, mes = n // 12, n % 12 + 1
    return date(anio, mes, min(dia.day, calendar.monthrange(anio, mes)[1]))


@dataclass(frozen=True, slots=True)
class Cuota:
    numero: int
    vence_el: date
    capital: Decimal
    interes: Decimal

    @property
    def importe(self) -> Decimal:
        return self.capital + self.interes


def armar_cuotas(
    deuda: Decimal, cantidad: int, tasa_anual: Decimal, primera: date, sistema: SistemaInteres
) -> list[Cuota]:
    """Las cuotas mensuales. El capital de todas suma exactamente la deuda."""
    if deuda <= 0:
        raise AntenaInvalida("No hay deuda para financiar.")
    if cantidad < 1:
        raise AntenaInvalida("Elegí cuántas cuotas.")
    mensual = tasa_anual / CIEN / 12
    if sistema is SistemaInteres.DIRECTO or mensual == 0:
        total_interes = importe(deuda * mensual * cantidad)
        capitales = _repartir(deuda, cantidad)
        intereses = _repartir(total_interes, cantidad)
    else:
        factor = (1 + mensual) ** cantidad
        fija = importe(deuda * mensual * factor / (factor - 1))
        capitales, intereses, saldo = [], [], deuda
        for i in range(cantidad):
            del_mes = importe(saldo * mensual)
            capital = saldo if i == cantidad - 1 else fija - del_mes
            capitales.append(capital)
            intereses.append(del_mes)
            saldo -= capital
    return [
        Cuota(i + 1, sumar_meses(primera, i), capitales[i], intereses[i]) for i in range(cantidad)
    ]


def _repartir(total: Decimal, partes: int) -> list[Decimal]:
    """En partes iguales; los centavos que sobran van en la última."""
    una = (total / partes).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return [una] * (partes - 1) + [total - una * (partes - 1)]


def estado_cargo(
    *, anulado: bool, pagado: bool, en_plan: bool, vence_el: date | None, hoy: date
) -> EstadoCargo:
    if anulado:
        return EstadoCargo.ANULADO
    if en_plan:
        return EstadoCargo.EN_PLAN
    if pagado:
        return EstadoCargo.PAGADO
    if vence_el is not None and vence_el < hoy:
        return EstadoCargo.VENCIDO
    return EstadoCargo.PENDIENTE


def faltan_para_habilitar(
    *,
    papeles: Sequence[str],
    impagos: Sequence[str],
    sin_liquidar: bool,
    falta_inspeccion: bool,
) -> list[str]:
    """Qué falta para habilitar, en palabras. Vacío: se puede."""
    faltan = [f"Adjuntar: {p}." for p in papeles]
    if sin_liquidar:
        faltan.append("Emitir lo que se paga por la habilitación.")
    faltan += [f"Cobrar: {p.lower()}." for p in impagos]
    if falta_inspeccion:
        faltan.append("Una inspección conforme.")
    return faltan


def numero_plan(anio: int, numero: int) -> str:
    return f"P-{numero:04d}/{anio}"
