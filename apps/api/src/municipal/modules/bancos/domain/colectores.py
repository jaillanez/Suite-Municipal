"""Colectores: cobradores que recaudan en la calle y rinden a Tesorería.

Cada colector tiene su número (el del informe de recaudaciones, por ejemplo «Colector n.º 56»), su
nombre y el porcentaje que le corresponde sobre lo que cobra (en el informe real: 10 %).

Cada **rendición** es lo que el colector entregó un día, de un ramo, por una vía:

- **Efectivo** (entra a la caja): Debe «Efectivo de colectores», Haber el recurso del ramo.
- **Depósito o transferencia a una cuenta del municipio**: entra al libro banco de esa cuenta como
  «Recaudación de colector» (para conciliarla con el extracto). Su asiento sale del libro banco:
  Debe el banco, Haber el recurso del ramo.
- **Tarjeta de crédito o débito**: Debe la cuenta puente de la tarjeta, Haber el recurso del ramo
  (ver `tarjetas.py`); suma en lo cobrado de la cuenta puente.

El asiento va siempre por lo **cobrado** (el bruto) y lleva el nombre del colector. El porcentaje
del colector no se descuenta del asiento: se lista aparte por período, para el expediente de pago
(como las comisiones de los canales).

Las cuentas contables salen de los vínculos (Tesorería → Configuración): ``colector:efectivo``,
``banco:<id>``, ``puente:<clase>`` y ``ramo:<ramo>``.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from municipal.modules.bancos.domain.asientos import CERO, Asiento, CuentaContable, _linea
from municipal.modules.bancos.domain.reglas import BancoInvalido, _numero
from municipal.modules.bancos.domain.tarjetas import (
    ClaseTarjeta,
    Ramo,
    clave_puente,
    clave_ramo,
    nombre_puente,
    nombre_ramo,
)

LARGO_NOMBRE = 120
LARGO_DETALLE = 300
NUMERO_MAXIMO = 99999
CLAVE_EFECTIVO = "colector:efectivo"
NOMBRE_EFECTIVO = "Efectivo recaudado por colectores"


class Destino(StrEnum):
    EFECTIVO = "efectivo"
    BANCO = "banco"
    TARJETA_CREDITO = "tarjeta_credito"
    TARJETA_DEBITO = "tarjeta_debito"


ETIQUETA_DESTINO = {
    Destino.EFECTIVO: "Efectivo (a la caja)",
    Destino.BANCO: "Depósito o transferencia a una cuenta del municipio",
    Destino.TARJETA_CREDITO: "Tarjeta de crédito",
    Destino.TARJETA_DEBITO: "Tarjeta de débito",
}

CLASE_DE_DESTINO = {
    Destino.TARJETA_CREDITO: ClaseTarjeta.CREDITO,
    Destino.TARJETA_DEBITO: ClaseTarjeta.DEBITO,
}


def leer_destino(valor: str | None) -> Destino:
    try:
        return Destino((valor or "").strip().lower())
    except ValueError as exc:
        raise BancoInvalido("Elegí cómo entregó el colector lo cobrado.") from exc


def validar_numero_colector(valor: int | str | None) -> int:
    try:
        n = int(str(valor).strip())
    except (TypeError, ValueError) as exc:
        raise BancoInvalido("El número de colector es un número entero.") from exc
    if not 1 <= n <= NUMERO_MAXIMO:
        raise BancoInvalido(f"El número de colector va de 1 a {NUMERO_MAXIMO}.")
    return n


def validar_nombre(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < 2:
        raise BancoInvalido("Completá el nombre del colector.")
    if len(limpio) > LARGO_NOMBRE:
        raise BancoInvalido(f"El nombre tiene hasta {LARGO_NOMBRE} caracteres.")
    return limpio


def validar_detalle(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_DETALLE:
        raise BancoInvalido(f"El detalle tiene hasta {LARGO_DETALLE} caracteres.")
    return limpio


def leer_porcentaje(valor: str | Decimal | int) -> Decimal:
    """De 0 a 100, con hasta 2 decimales («10», «7,5»)."""
    numero = _numero(valor, "el porcentaje")
    if not CERO <= numero <= Decimal("100"):
        raise BancoInvalido("El porcentaje va de 0 a 100.")
    return numero


def comision(importe: Decimal, porcentaje: Decimal) -> Decimal:
    """Lo que le corresponde al colector, redondeado al centavo."""
    return (importe * porcentaje / Decimal("100")).quantize(Decimal("0.01"), ROUND_HALF_UP)


def asiento_rendicion(
    vinculos: dict[str, CuentaContable],
    *,
    destino: Destino,
    ramo: Ramo,
    importe: Decimal,
    banco: tuple[str, str] | None = None,
) -> Asiento:
    """Debe donde quedó lo cobrado (efectivo, banco o cuenta puente), Haber el recurso del ramo.

    ``banco``: (clave, nombre) de la cuenta bancaria, para el destino «banco».
    """
    if destino == Destino.EFECTIVO:
        clave, que = CLAVE_EFECTIVO, NOMBRE_EFECTIVO
    elif destino == Destino.BANCO:
        if banco is None:
            raise BancoInvalido("Falta la cuenta bancaria de la rendición.")
        clave, que = banco
    else:
        clase = CLASE_DE_DESTINO[destino]
        clave, que = clave_puente(clase), nombre_puente(clase)
    return Asiento(
        [
            _linea(vinculos, clave, que, importe, CERO),
            _linea(vinculos, clave_ramo(ramo), nombre_ramo(ramo), CERO, importe),
        ]
    )
