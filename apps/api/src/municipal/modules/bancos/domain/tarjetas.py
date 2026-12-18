"""Cobros con tarjeta y su cuenta puente.

Lo que se cobra con tarjeta en la ventanilla no entra al banco ese día: la procesadora (Fiserv) lo
liquida después, con su número de liquidación, y acredita el **neto** (ya descontados el arancel,
su IVA y, en crédito, el descuento financiero). Por eso se usa una cuenta puente:

1. El día del cobro (sale del parte de Tesorería): Debe la cuenta puente de la clase de tarjeta
   (crédito o débito) y Haber el recurso del ramo (Inmuebles, Comercio o Varios), por el importe
   cobrado.
2. Cuando la procesadora acredita: Debe el banco por el neto y la comisión del canal por lo
   descontado; Haber la cuenta puente por el **bruto** de las liquidaciones. Ese asiento sale del
   movimiento del libro banco (recaudación por canal) que tiene vinculadas las liquidaciones.

La cuenta puente queda en cero cuando todo lo cobrado se liquidó. Para controlarla se compara, por
**fecha de operación** y clase, lo cobrado con lo que presentan las liquidaciones: así una
liquidación que trae operaciones viejas cae en el día en que se cobraron y no en el de pago.

Las cuentas contables salen de los vínculos (Tesorería → Configuración), con estas claves:

- ``puente:credito`` y ``puente:debito``: la cuenta puente de cada clase.
- ``ramo:inmuebles``, ``ramo:comercio`` y ``ramo:varios``: el recurso de cada ramo.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from municipal.modules.bancos.domain.asientos import CERO, Asiento, CuentaContable, _linea
from municipal.modules.bancos.domain.reglas import BancoInvalido, _numero, leer_importe

LARGO_TARJETA = 40
LARGO_NUMERO = 30
LARGO_DETALLE = 200


class ClaseTarjeta(StrEnum):
    CREDITO = "credito"
    DEBITO = "debito"


ETIQUETA_CLASE = {ClaseTarjeta.CREDITO: "Crédito", ClaseTarjeta.DEBITO: "Débito"}


class Ramo(StrEnum):
    INMUEBLES = "inmuebles"
    COMERCIO = "comercio"
    VARIOS = "varios"


ETIQUETA_RAMO = {Ramo.INMUEBLES: "Inmuebles", Ramo.COMERCIO: "Comercio", Ramo.VARIOS: "Varios"}


def clave_puente(clase: ClaseTarjeta) -> str:
    return f"puente:{clase.value}"


def clave_ramo(ramo: Ramo) -> str:
    return f"ramo:{ramo.value}"


def nombre_puente(clase: ClaseTarjeta) -> str:
    return f"Tarjetas de {ETIQUETA_CLASE[clase].lower()} a cobrar (cuenta puente)"


def nombre_ramo(ramo: Ramo) -> str:
    return f"Recaudación de {ETIQUETA_RAMO[ramo]} (recurso)"


def leer_clase(valor: str | None) -> ClaseTarjeta:
    try:
        return ClaseTarjeta((valor or "").strip().lower())
    except ValueError as exc:
        raise BancoInvalido("Elegí si es tarjeta de crédito o de débito.") from exc


def leer_ramo(valor: str | None) -> Ramo:
    try:
        return Ramo((valor or "").strip().lower())
    except ValueError as exc:
        raise BancoInvalido("Elegí el ramo: Inmuebles, Comercio o Varios.") from exc


def _texto(valor: str | None, que: str, largo: int, *, obligatorio: bool) -> str:
    limpio = " ".join((valor or "").split())
    if obligatorio and not limpio:
        raise BancoInvalido(f"Completá {que}.")
    if len(limpio) > largo:
        raise BancoInvalido(f"{que.capitalize()} tiene hasta {largo} caracteres.")
    return limpio


def validar_tarjeta(valor: str | None) -> str:
    """Marca de la tarjeta, como figura en la liquidación: «Visa», «Mastercard»…"""
    return _texto(valor, "la tarjeta (por ejemplo, Visa)", LARGO_TARJETA, obligatorio=True)


def validar_numero(valor: str | None) -> str:
    """Número de liquidación de la procesadora."""
    limpio = _texto(valor, "el número de liquidación", LARGO_NUMERO, obligatorio=True)
    return limpio


def validar_detalle(valor: str | None) -> str:
    return _texto(valor, "el detalle", LARGO_DETALLE, obligatorio=False)


def leer_descuento(valor: str | Decimal | int | None, que: str) -> Decimal:
    """Arancel, IVA u otros descuentos: cero o más."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return CERO
    numero = _numero(valor, que)
    if numero < 0:
        raise BancoInvalido(f"{que.capitalize()} no puede ser negativo.")
    return numero


@dataclass(frozen=True, slots=True)
class Liquidacion:
    bruto: Decimal
    arancel: Decimal
    iva: Decimal
    otros: Decimal

    @property
    def descuentos(self) -> Decimal:
        return self.arancel + self.iva + self.otros

    @property
    def neto(self) -> Decimal:
        return self.bruto - self.descuentos


def leer_liquidacion(
    bruto: str | Decimal | int,
    arancel: str | Decimal | int | None,
    iva: str | Decimal | int | None,
    otros: str | Decimal | int | None,
    neto: str | Decimal | int,
) -> Liquidacion:
    """Lee los importes y controla que bruto − arancel − IVA − otros = neto, al centavo."""
    liq = Liquidacion(
        leer_importe(bruto, "el bruto"),
        leer_descuento(arancel, "el arancel"),
        leer_descuento(iva, "el IVA"),
        leer_descuento(otros, "los otros descuentos"),
    )
    declarado = leer_importe(neto, "el neto")
    if liq.neto <= 0:
        raise BancoInvalido("Los descuentos no pueden ser iguales o mayores que el bruto.")
    if liq.neto != declarado:
        raise BancoInvalido(
            f"No cierra: bruto menos descuentos da {_pesos(liq.neto)} y el neto cargado es "
            f"{_pesos(declarado)}. Revisá los importes de la liquidación."
        )
    return liq


def validar_fechas(operacion: date, pago: date, hoy: date) -> None:
    if operacion > pago:
        raise BancoInvalido("La fecha de operación no puede ser posterior a la de pago.")
    if operacion > hoy:
        raise BancoInvalido("La fecha de operación no puede ser posterior a hoy.")


def _pesos(valor: Decimal) -> str:
    entero, _, dec = f"{valor:,.2f}".partition(".")
    return f"$ {entero.replace(',', '.')},{dec}"


def asiento_cobro(
    vinculos: dict[str, CuentaContable], *, clase: ClaseTarjeta, ramo: Ramo, importe: Decimal
) -> Asiento:
    """Día del cobro: Debe la cuenta puente de la clase, Haber el recurso del ramo."""
    return Asiento(
        [
            _linea(vinculos, clave_puente(clase), nombre_puente(clase), importe, CERO),
            _linea(vinculos, clave_ramo(ramo), nombre_ramo(ramo), CERO, importe),
        ]
    )


@dataclass(frozen=True, slots=True)
class LiquidacionDeMovimiento:
    clase: ClaseTarjeta
    bruto: Decimal
    neto: Decimal


def puentes_de(liquidaciones: list[LiquidacionDeMovimiento]) -> list[tuple[str, str, Decimal]]:
    """Haber del asiento de la acreditación: el bruto de las liquidaciones, por clase."""
    por_clase: dict[ClaseTarjeta, Decimal] = {}
    for liq in liquidaciones:
        por_clase[liq.clase] = por_clase.get(liq.clase, CERO) + liq.bruto
    return [
        (clave_puente(c), nombre_puente(c), por_clase[c]) for c in ClaseTarjeta if c in por_clase
    ]


def aviso_acreditacion(importe: Decimal, liquidaciones: list[LiquidacionDeMovimiento]) -> str:
    """Vacío si el neto de las liquidaciones vinculadas es lo que acreditó el banco."""
    neto = sum((x.neto for x in liquidaciones), CERO)
    if neto == importe:
        return ""
    return (
        f"Las liquidaciones vinculadas suman un neto de {_pesos(neto)} y el banco acreditó "
        f"{_pesos(importe)}: falta vincular alguna o sobra alguna."
    )


@dataclass(frozen=True, slots=True)
class FilaPuente:
    fecha: date  # de operación
    clase: ClaseTarjeta
    cobrado: Decimal
    liquidado: Decimal

    @property
    def diferencia(self) -> Decimal:
        """Positiva: cobrado que todavía no liquidó la procesadora."""
        return self.cobrado - self.liquidado


def resumen_puente(
    cobros: list[tuple[date, ClaseTarjeta, Decimal]],
    liquidaciones: list[tuple[date, ClaseTarjeta, Decimal]],
) -> list[FilaPuente]:
    """Cobrado contra liquidado (bruto) por fecha de operación y clase, ordenado."""
    cobrado: dict[tuple[date, ClaseTarjeta], Decimal] = {}
    liquidado: dict[tuple[date, ClaseTarjeta], Decimal] = {}
    for f, c, imp in cobros:
        cobrado[(f, c)] = cobrado.get((f, c), CERO) + imp
    for f, c, imp in liquidaciones:
        liquidado[(f, c)] = liquidado.get((f, c), CERO) + imp
    orden = list(ClaseTarjeta)
    claves = sorted(set(cobrado) | set(liquidado), key=lambda k: (k[0], orden.index(k[1])))
    return [
        FilaPuente(f, c, cobrado.get((f, c), CERO), liquidado.get((f, c), CERO)) for f, c in claves
    ]
