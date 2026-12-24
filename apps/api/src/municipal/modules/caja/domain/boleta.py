"""Código de barras de las boletas de Rentas (Contribución sobre Inmuebles y similares).

El formato se sacó de las boletas reales que emite hoy Rentas (talón «para entidad
recaudadora»), comparando el código con lo impreso en cada talón. Son 50 números:

====================  =========  ==================================================
Posiciones (desde 1)  Largo      Qué es
====================  =========  ==================================================
1-4                   4          Código del municipio en la boleta (hoy «6404»).
5-12                  8          Importe al primer vencimiento (6 enteros, 2 decimales).
13-17                 5          Primer vencimiento: año (2) + día del año (3). Puede pasar
                                 de 365: sigue en el año siguiente (un sellado del 22/12/2026
                                 trae 387 = 22/01/2027).
18-19                 2          Código de la boleta («03» en inmuebles, y también en los
                                 sellados de Tesorería: no alcanza para distinguirlos).
20-31                 12         Número de boleta.
32-38                 7          Recargo al segundo vencimiento (5 enteros, 2 decimales).
39-40                 2          Días del primer al segundo vencimiento.
41-48                 8          Sin uso en las boletas vistas (todo ceros).
49-50                 2          Dígitos verificadores (secuencia 1-3-5-7-9).
====================  =========  ==================================================

Comprobado: las 8 boletas del ejemplo (anual, semestral y mensuales) dan exactamente los importes,
vencimientos y números de boleta impresos, y los dos verificadores coinciden.

El primer vencimiento se usa tal cual viene en el código, aunque caiga sábado o domingo (una
boleta de diciembre de 2026 trae 27/12, domingo, y así está impresa). El segundo se calcula con
los días del código y, si cae sábado o domingo, se corre al lunes, como en la boleta impresa (la
anual: 10/04 + 30 días = domingo 10/05, impreso 11/05). Los feriados no se conocen: un vencimiento
en feriado no se corre.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from municipal.shared.domain.dinero import formatear_pesos, importe
from municipal.shared.domain.tiempo import formatear_fecha

LARGO_CODIGO = 50
_PESOS = (3, 5, 7, 9)


class BoletaInvalida(ValueError):
    """El código leído no es una boleta válida. El mensaje es para el usuario."""


class BoletaVencida(BoletaInvalida):
    """La boleta pasó su último vencimiento."""


def digito_verificador(numeros: str) -> str:
    """Verificador de la secuencia 1-3-5-7-9 (el que usan los códigos de cobranza)."""
    suma = 0
    for i, d in enumerate(numeros):
        peso = 1 if i == 0 else _PESOS[(i - 1) % 4]
        suma += int(d) * peso
    return str((suma // 2) % 10)


def _corrida_a_habil(dia: date) -> date:
    while dia.weekday() >= 5:  # sábado o domingo
        dia += timedelta(days=1)
    return dia


@dataclass(frozen=True, slots=True)
class Boleta:
    codigo: str
    municipio: str
    tributo: str
    numero: str
    importe_1: Decimal
    vencimiento_1: date
    importe_2: Decimal | None  # None si la boleta tiene un solo vencimiento
    vencimiento_2: date | None

    @property
    def ultimo_vencimiento(self) -> date:
        return self.vencimiento_2 or self.vencimiento_1

    def a_cobrar(self, hoy: date) -> tuple[Decimal, date]:
        """Importe que corresponde hoy y el vencimiento que aplica.

        Pasado el último vencimiento la boleta no se cobra: la reliquida Rentas.
        """
        if hoy <= self.vencimiento_1:
            return self.importe_1, self.vencimiento_1
        if (
            self.vencimiento_2 is not None
            and self.importe_2 is not None
            and hoy <= self.vencimiento_2
        ):
            return self.importe_2, self.vencimiento_2
        raise BoletaVencida(
            f"La boleta n.º {self.numero} venció el {formatear_fecha(self.ultimo_vencimiento)}: "
            "pedí al contribuyente una boleta actualizada en Rentas."
        )

    def detalle(self, vencimiento: date) -> str:
        return f"Boleta n.º {self.numero} · vto. {formatear_fecha(vencimiento)}"

    def describir(self) -> str:
        texto = (
            f"Boleta n.º {self.numero}: {formatear_pesos(self.importe_1)} hasta el "
            f"{formatear_fecha(self.vencimiento_1)}"
        )
        if self.vencimiento_2 is not None and self.importe_2 is not None:
            texto += (
                f"; {formatear_pesos(self.importe_2)} hasta el "
                f"{formatear_fecha(self.vencimiento_2)}"
            )
        return texto


def leer_codigo(valor: str | None) -> Boleta:
    """Lee el código de barras (lo que escribe el lector o lo que tipea el cajero)."""
    codigo = "".join(ch for ch in (valor or "") if not ch.isspace())
    if not codigo:
        raise BoletaInvalida("Pasá el lector por el código de barras de la boleta.")
    if not codigo.isdigit():
        raise BoletaInvalida("El código de barras de la boleta lleva solo números.")
    if len(codigo) != LARGO_CODIGO:
        raise BoletaInvalida(
            f"El código de barras de la boleta tiene {LARGO_CODIGO} números y se leyeron "
            f"{len(codigo)}. Volvé a pasar el lector."
        )
    primero = digito_verificador(codigo[:48])
    segundo = digito_verificador(codigo[:48] + primero)
    if codigo[48:] != primero + segundo:
        raise BoletaInvalida(
            "El código no se leyó bien (no coinciden los dígitos verificadores). "
            "Volvé a pasar el lector."
        )
    anio = 2000 + int(codigo[12:14])
    dia_del_anio = int(codigo[14:17])
    try:
        base = date(anio, 1, 1) + timedelta(days=dia_del_anio - 1)
    except (OverflowError, ValueError) as exc:  # pragma: no cover - fechas fuera de rango
        raise BoletaInvalida("El vencimiento del código de barras no es válido.") from exc
    if dia_del_anio < 1:
        raise BoletaInvalida("El vencimiento del código de barras no es válido.")
    importe_1 = importe(Decimal(int(codigo[4:12])) / 100)
    if importe_1 <= 0:
        raise BoletaInvalida("La boleta no tiene importe a pagar.")
    recargo = importe(Decimal(int(codigo[31:38])) / 100)
    dias = int(codigo[38:40])
    vencimiento_1 = base
    if recargo > 0 or dias > 0:
        importe_2: Decimal | None = importe(importe_1 + recargo)
        vencimiento_2: date | None = _corrida_a_habil(base + timedelta(days=dias))
    else:
        importe_2 = vencimiento_2 = None
    return Boleta(
        codigo=codigo,
        municipio=codigo[0:4],
        tributo=codigo[17:19],
        numero=str(int(codigo[19:31])),
        importe_1=importe_1,
        vencimiento_1=vencimiento_1,
        importe_2=importe_2,
        vencimiento_2=vencimiento_2,
    )
