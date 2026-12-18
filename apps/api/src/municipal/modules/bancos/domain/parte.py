"""Parte de Tesorería: transferencias y QR del día, por ramo, contra lo que entró al banco.

El parte diario de Tesorería dice cuánto se cobró por transferencia (y por QR) cada día y de qué
ramo («TRANSFERENCIA INMUEBLE», «TRANSFERENCIA COMERCIO», «TRANSFERENCIA VARIOS»). En el extracto
esas transferencias no aparecen igual: vienen de a una, divididas o sumadas, y algunas llegan otro
día. Por eso:

1. Tesorería carga el **parte** del día: fecha, medio (transferencia o QR), la cuenta donde entra
   (transferencias: Banco San Juan 640; QR: Santander) y el importe de cada ramo.
2. Después **confirma** los créditos del libro banco que corresponden a ese parte, tildándolos uno
   por uno. Un crédito de otro día (una boleta que quedó pendiente) se puede confirmar en el parte
   al que pertenece.
3. Cuando lo confirmado suma lo del parte, el asiento del parte queda completo: Debe el banco por lo
   que entró, Debe la comisión del canal si el banco acreditó el neto (QR), y Haber el recurso de
   cada ramo por lo que dice el parte. Es decir, siempre por el **bruto**.

Los créditos confirmados no llevan asiento propio en el libro banco: su asiento es el del parte.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from municipal.modules.bancos.domain.asientos import (
    CERO,
    Asiento,
    CuentaContable,
    _linea,
    clave_comision,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido, Tipo, _numero
from municipal.modules.bancos.domain.tarjetas import Ramo, clave_ramo, nombre_ramo
from municipal.shared.domain.dinero import formatear_pesos

LARGO_DETALLE = 200

# Créditos del libro banco que se pueden confirmar en un parte.
TIPOS_CONFIRMABLES = (Tipo.TRANSFERENCIA_RECIBIDA, Tipo.CREDITO_BANCARIO, Tipo.RECAUDACION)


class Medio(StrEnum):
    TRANSFERENCIA = "transferencia"
    QR = "qr"


ETIQUETA_MEDIO = {Medio.TRANSFERENCIA: "Transferencias", Medio.QR: "QR"}


def leer_medio(valor: str | None) -> Medio:
    try:
        return Medio((valor or "").strip().lower())
    except ValueError as exc:
        raise BancoInvalido("Elegí si es transferencia o QR.") from exc


def leer_ramos(valores: Mapping[str, str | Decimal | None]) -> dict[Ramo, Decimal]:
    """Importe de cada ramo del parte («» o cero = no hubo). Tiene que haber al menos uno."""
    salida: dict[Ramo, Decimal] = {}
    for clave, valor in valores.items():
        try:
            ramo = Ramo(clave)
        except ValueError as exc:
            raise BancoInvalido("Ramo desconocido.") from exc
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            continue
        numero = _numero(valor, f"el importe de {nombre_corto(ramo)}")
        if numero < CERO:
            raise BancoInvalido(f"El importe de {nombre_corto(ramo)} no puede ser negativo.")
        if numero > CERO:
            salida[ramo] = numero
    if not salida:
        raise BancoInvalido("Cargá el importe de al menos un ramo.")
    return {r: salida[r] for r in Ramo if r in salida}


def nombre_corto(ramo: Ramo) -> str:
    return {Ramo.INMUEBLES: "Inmuebles", Ramo.COMERCIO: "Comercio", Ramo.VARIOS: "Varios"}[ramo]


def validar_detalle(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_DETALLE:
        raise BancoInvalido(f"El detalle tiene hasta {LARGO_DETALLE} caracteres.")
    return limpio


@dataclass(frozen=True, slots=True)
class Confirmado:
    """Un crédito del libro banco confirmado en el parte."""

    importe: Decimal  # lo que entró al banco
    bruto: Decimal | None = None  # si es una recaudación de un canal que acredita el neto
    canal: tuple[object, str] | None = None  # (id, nombre) del canal, si tiene
    acredita_neto: bool = False

    @property
    def cobrado(self) -> Decimal:
        """Lo que cuenta contra el parte: el bruto si el banco acreditó el neto."""
        if self.acredita_neto and self.bruto is not None:
            return self.bruto
        return self.importe


def total(ramos: Mapping[Ramo, Decimal]) -> Decimal:
    return sum(ramos.values(), CERO)


def confirmado(confirmados: list[Confirmado]) -> Decimal:
    return sum((c.cobrado for c in confirmados), CERO)


def aviso_parte(ramos: Mapping[Ramo, Decimal], confirmados: list[Confirmado]) -> str:
    """Por qué el parte todavía no cierra, o «» si cierra."""
    sin_bruto = [c for c in confirmados if c.acredita_neto and c.bruto is None]
    if sin_bruto:
        return (
            "Hay créditos de un canal que acredita el neto sin el bruto cargado: cargalo en la "
            "conciliación."
        )
    diferencia = total(ramos) - confirmado(confirmados)
    if diferencia > CERO:
        return f"Falta confirmar {formatear_pesos(diferencia)} del banco."
    if diferencia < CERO:
        return f"Lo confirmado supera el parte en {formatear_pesos(-diferencia)}."
    return ""


def asiento_parte(
    vinculos: dict[str, CuentaContable],
    *,
    banco: tuple[str, str],
    ramos: Mapping[Ramo, Decimal],
    confirmados: list[Confirmado],
) -> Asiento:
    """Debe el banco (lo que entró) y la comisión de cada canal que acreditó el neto; Haber cada
    ramo por lo del parte. ``banco``: (clave, nombre) de la cuenta bancaria."""
    clave_b, nombre_b = banco
    lineas = []
    entro = sum((c.importe for c in confirmados), CERO)
    if entro > CERO:
        lineas.append(_linea(vinculos, clave_b, nombre_b, entro, CERO))
    comisiones: dict[object, tuple[str, Decimal]] = {}
    for c in confirmados:
        if c.canal is not None and c.acredita_neto and c.bruto is not None and c.bruto > c.importe:
            id_canal, nombre = c.canal
            previo = comisiones.get(id_canal, (nombre, CERO))[1]
            comisiones[id_canal] = (nombre, previo + c.bruto - c.importe)
    for id_canal, (nombre, imp) in comisiones.items():
        lineas.append(_linea(vinculos, clave_comision(id_canal), f"Comisión {nombre}", imp, CERO))
    for ramo, imp in ramos.items():
        lineas.append(_linea(vinculos, clave_ramo(ramo), nombre_ramo(ramo), CERO, imp))
    return Asiento(lineas, aviso=aviso_parte(ramos, confirmados))
