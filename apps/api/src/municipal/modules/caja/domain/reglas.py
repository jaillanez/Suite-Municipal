"""Reglas de la caja de Tesorería (etapa 13).

El municipio cobra las tasas en la caja de Tesorería o por transferencia (la transferencia se
registra en el libro banco). En la caja:

1. **Apertura** del día: el cajero (un integrante de la oficina de Tesorería) abre la caja con el
   efectivo con que arranca. Se propone el efectivo contado al cerrar la vez anterior; si es otro
   importe, se explica el motivo.
2. **Cobros**: cada cobro lleva un recibo con número correlativo por año, el contribuyente, uno o
   más conceptos (los carga Tesorería en Configuración: no se inventan) y el medio: efectivo,
   cheque, tarjeta (en un posnet de la caja) o transferencia (a una cuenta del municipio). Las
   boletas de Rentas se leen con el lector de código de barras (ver `boleta.py`): el importe y el
   vencimiento salen del código. Un cobro se anula con motivo mientras la caja está abierta.
   Solo el efectivo cuenta en el arqueo; la tarjeta pasa a Tesorería → Tarjetas (cuenta puente) y
   la transferencia se confirma con el crédito del extracto en la conciliación.
3. **Depósitos** en una cuenta del municipio: el efectivo que se deposita y los cheques en cartera
   que se eligen. El depósito entra solo al libro banco de esa cuenta.
4. **Cierre con arqueo**: se cuenta el efectivo. Lo esperado es el efectivo de apertura + los cobros
   en efectivo − el efectivo depositado. Si hay diferencia (sobrante o faltante) se explica el
   motivo. Con el cierre queda el parte diario para imprimir y la caja no se modifica más.

Los cheques recibidos quedan «en cartera» de la caja hasta que se depositan, aunque se cierre el
día. Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from municipal.modules.bancos.domain.reglas import BancoInvalido, leer_importe, leer_saldo
from municipal.shared.domain.dinero import formatear_pesos, importe


class CajaInvalida(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class Medio(StrEnum):
    EFECTIVO = "efectivo"
    CHEQUE = "cheque"
    TARJETA = "tarjeta"
    TRANSFERENCIA = "transferencia"


ETIQUETA_MEDIO: dict[Medio, str] = {
    Medio.EFECTIVO: "Efectivo",
    Medio.CHEQUE: "Cheque",
    Medio.TARJETA: "Tarjeta",
    Medio.TRANSFERENCIA: "Transferencia",
}

LARGO_NOMBRE = 120
LARGO_CONTRIBUYENTE = 200
LARGO_DOCUMENTO = 20
LARGO_DETALLE = 200
LARGO_BANCO = 80
LARGO_CHEQUE = 30
MAXIMO_LINEAS = 30
_DOCUMENTO = re.compile(r"^[0-9]{7,11}$")
_CHEQUE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .\-/]*$")


def _texto(valor: str | None, que: str, maximo: int, minimo: int = 2) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < minimo:
        raise CajaInvalida(f"Escribí {que}.")
    if len(limpio) > maximo:
        raise CajaInvalida(f"{que.capitalize()} no puede superar {maximo} caracteres.")
    return limpio


def validar_nombre_caja(valor: str | None) -> str:
    return _texto(valor, "el nombre de la caja", LARGO_NOMBRE, 2)


def validar_nombre_concepto(valor: str | None) -> str:
    return _texto(valor, "el nombre del concepto", LARGO_NOMBRE, 3)


def validar_contribuyente(valor: str | None) -> str:
    return _texto(valor, "quién paga (nombre o razón social)", LARGO_CONTRIBUYENTE, 3)


def validar_documento(valor: str | None) -> str:
    """DNI o CUIT de quien paga, opcional: solo números (7 a 11)."""
    limpio = (valor or "").replace("-", "").replace(".", "").replace(" ", "").strip()
    if limpio and not _DOCUMENTO.match(limpio):
        raise CajaInvalida("El DNI o CUIT va con 7 a 11 números (por ejemplo, 20-27350028-7).")
    return limpio


def validar_detalle(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_DETALLE:
        raise CajaInvalida(f"El detalle no puede superar {LARGO_DETALLE} caracteres.")
    return limpio


def leer_medio(valor: str | None) -> Medio:
    try:
        return Medio((valor or "").strip())
    except ValueError as exc:
        raise CajaInvalida("Elegí el medio: efectivo, tarjeta, transferencia o cheque.") from exc


def validar_cheque(banco: str | None, numero: str | None) -> tuple[str, str]:
    b = _texto(banco, "el banco del cheque", LARGO_BANCO, 2)
    n = _texto(numero, "el número del cheque", LARGO_CHEQUE, 1)
    if not _CHEQUE.match(n):
        raise CajaInvalida("El número del cheque va con números, letras y guiones.")
    return b, n


LARGO_MARCA = 40
LARGO_CUPON = 30
LARGO_REFERENCIA = 40
_CODIGO_BOLETA = re.compile(r"^[0-9]{2}$")


def validar_codigo_boleta(valor: str | None) -> str | None:
    """Código de tributo de la boleta de Rentas: dos números («03») o nada."""
    limpio = (valor or "").strip()
    if not limpio:
        return None
    if not _CODIGO_BOLETA.match(limpio):
        raise CajaInvalida("El código de la boleta son dos números (por ejemplo, 03).")
    return limpio


def validar_tarjeta(marca: str | None, cupon: str | None) -> tuple[str, str]:
    """Marca (obligatoria, como figura en el ticket del posnet) y n.º de cupón (opcional)."""
    m = _texto(marca, "la tarjeta (por ejemplo, Visa)", LARGO_MARCA, 2)
    c = " ".join((cupon or "").split())
    if len(c) > LARGO_CUPON:
        raise CajaInvalida(f"El número de cupón no puede superar {LARGO_CUPON} caracteres.")
    return m, c


def validar_referencia(valor: str | None) -> str:
    """N.º de operación de la transferencia (opcional)."""
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_REFERENCIA:
        raise CajaInvalida(
            f"El número de operación no puede superar {LARGO_REFERENCIA} caracteres."
        )
    return limpio


def monto(valor: str | Decimal | int, que: str) -> Decimal:
    """Mayor que cero."""
    try:
        return leer_importe(valor, que)
    except BancoInvalido as exc:
        raise CajaInvalida(str(exc)) from exc


def monto_o_cero(valor: str | Decimal | int, que: str) -> Decimal:
    """Cero o más."""
    try:
        numero = leer_saldo(valor if valor != "" else "0", que)
    except BancoInvalido as exc:
        raise CajaInvalida(str(exc)) from exc
    if numero < 0:
        raise CajaInvalida(f"{que.capitalize()} no puede ser negativo.")
    return numero


def numero_recibo(anio: int, numero: int) -> str:
    return f"{numero:06d}/{anio}"


@dataclass(frozen=True, slots=True)
class Arqueo:
    fondo_inicial: Decimal
    cobrado_efectivo: Decimal
    depositado_efectivo: Decimal
    esperado: Decimal
    contado: Decimal | None
    diferencia: Decimal | None  # contado − esperado: + sobrante, − faltante


def arqueo(
    *,
    fondo_inicial: Decimal,
    cobrado_efectivo: Decimal,
    depositado_efectivo: Decimal,
    contado: Decimal | None = None,
) -> Arqueo:
    esperado = importe(fondo_inicial + cobrado_efectivo - depositado_efectivo)
    return Arqueo(
        fondo_inicial=importe(fondo_inicial),
        cobrado_efectivo=importe(cobrado_efectivo),
        depositado_efectivo=importe(depositado_efectivo),
        esperado=esperado,
        contado=None if contado is None else importe(contado),
        diferencia=None if contado is None else importe(contado - esperado),
    )


def exigir_efectivo_disponible(disponible: Decimal, a_depositar: Decimal) -> None:
    if a_depositar > disponible:
        raise CajaInvalida(
            "No se puede depositar más efectivo del que hay en la caja "
            f"({formatear_pesos(disponible)})."
        )
