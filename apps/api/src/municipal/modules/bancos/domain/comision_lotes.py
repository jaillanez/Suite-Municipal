"""De qué depósito es cada comisión que el banco debita aparte.

Hay canales que acreditan el total cobrado y debitan la comisión en otro renglón, el mismo día. La
comisión (sin IVA) es un porcentaje fijo del depósito; el canal puede tener más de uno (Plus Pago:
1,15 % y 2,15 %). A veces una sola comisión junta varios depósitos con comprobantes consecutivos.

Es información para revisar: no concilia ni agrega movimientos. Comprobado con los resúmenes del
Banco San Juan de enero a noviembre de 2026.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from municipal.modules.bancos.domain.recaudacion import Acredita, comision_esperada
from municipal.modules.bancos.domain.reglas import BancoInvalido

MAXIMO_TASAS = 5
# El banco redondea cobro por cobro: el total se aparta centavos del porcentaje.
MARGEN_LOTE = Decimal("0.50")
# Una comisión que no da el porcentaje, pero se aparta menos que esto, se muestra como posible.
DESVIO_MAXIMO = Decimal("0.10")


def leer_tasas(valor: str | None, acredita: Acredita) -> tuple[Decimal, ...]:
    """«1,15; 2,15» → porcentajes. Vacío = no se controla."""
    partes = [p.replace("%", "").strip() for p in (valor or "").split(";")]
    partes = [p for p in partes if p]
    if not partes:
        return ()
    if acredita != Acredita.BRUTO:
        raise BancoInvalido(
            "Los porcentajes de la comisión debitada van solo si el banco acredita el total."
        )
    salida: list[Decimal] = []
    for p in partes:
        if not re.fullmatch(r"\d{1,2}([.,]\d{1,4})?", p):
            raise BancoInvalido(
                "Escribí los porcentajes separados por punto y coma. Ejemplo: 1,15; 2,15."
            )
        try:
            numero = Decimal(p.replace(",", ".")).quantize(Decimal("0.0001"))
        except InvalidOperation as exc:  # pragma: no cover - lo filtra la expresión de arriba
            raise BancoInvalido("El porcentaje no es válido. Ejemplo: 1,15.") from exc
        if numero <= 0:
            raise BancoInvalido("Cada porcentaje tiene que ser mayor a cero.")
        if numero not in salida:
            salida.append(numero)
    if len(salida) > MAXIMO_TASAS:
        raise BancoInvalido(f"Cargá hasta {MAXIMO_TASAS} porcentajes.")
    return tuple(salida)


def unir_tasas(tasas: tuple[Decimal, ...]) -> str:
    return "; ".join(f"{t.normalize():f}".replace(".", ",") for t in tasas)


@dataclass(frozen=True, slots=True)
class Lote:
    clave: object
    comprobante: str
    importe: Decimal


@dataclass(frozen=True, slots=True)
class Vinculo:
    comision: object
    lotes: tuple[object, ...]
    total: Decimal  # de los lotes
    tasa: Decimal
    esperada: Decimal
    coincide: bool


def _tramos(lotes: list[Lote]) -> list[tuple[Lote, ...]]:
    """Cada lote solo y cada tramo de comprobantes consecutivos."""
    orden = sorted(lotes, key=lambda x: (len(x.comprobante), x.comprobante))
    salida: list[tuple[Lote, ...]] = [(x,) for x in orden]
    for i in range(len(orden)):
        for j in range(i + 1, len(orden)):
            a, b = orden[j - 1].comprobante, orden[j].comprobante
            if not (a.isdecimal() and b.isdecimal() and int(b) == int(a) + 1):
                break
            salida.append(tuple(orden[i : j + 1]))
    return salida


def vincular(
    lotes: list[Lote], comisiones: list[tuple[object, Decimal]], tasas: tuple[Decimal, ...]
) -> list[Vinculo]:
    """Las comisiones de un canal en un día con sus depósitos. Solo sin dudas: si una comisión da
    con dos depósitos distintos, no se vincula.

    Lo que no da ningún porcentaje se vincula con ``coincide=False`` solo si queda una única
    comisión y un único depósito cercano entre los que sobraron."""
    libres = list(lotes)
    pendientes = list(comisiones)
    salida: list[Vinculo] = []

    def candidatos(importe: Decimal, exacto: bool) -> list[Vinculo]:
        hallados = []
        for tramo in _tramos(libres):
            total = sum((x.importe for x in tramo), Decimal(0))
            for tasa in tasas:
                esperada = comision_esperada(total, tasa)
                margen = MARGEN_LOTE if exacto else esperada * DESVIO_MAXIMO
                if abs(esperada - importe) <= margen:
                    claves = tuple(x.clave for x in tramo)
                    hallados.append(Vinculo(None, claves, total, tasa, esperada, exacto))
        return hallados

    def tomar(clave: object, v: Vinculo) -> None:
        salida.append(Vinculo(clave, v.lotes, v.total, v.tasa, v.esperada, v.coincide))
        libres[:] = [x for x in libres if x.clave not in v.lotes]

    avanzo = True
    while avanzo and pendientes:
        avanzo = False
        for clave, importe in list(pendientes):
            hallados = candidatos(importe, exacto=True)
            if len(hallados) == 1:
                tomar(clave, hallados[0])
                pendientes.remove((clave, importe))
                avanzo = True
    if len(pendientes) == 1:
        clave, importe = pendientes[0]
        if not candidatos(importe, exacto=True):
            cercanos = candidatos(importe, exacto=False)
            if len(cercanos) == 1:
                tomar(clave, cercanos[0])
    return salida
