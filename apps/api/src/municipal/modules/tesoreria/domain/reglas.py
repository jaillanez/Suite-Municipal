"""Reglas de la orden de pago y el pago (etapa 10 del circuito del expediente de compra).

Sale del expediente real 8192-D-2026, después del compromiso de gastos:

1. Contaduría emite la **orden de pago** («Afectación presupuestaria — Orden de pago», en el
   expediente n.º 4.487): número propio por año, expediente, preventiva, compromiso y decreto, el
   importe en letras («Por intermedio de Tesorería, páguese a los beneficiarios la cantidad de
   pesos…»), la fecha de vencimiento de la obligación y un renglón por beneficiario con su CUIT,
   la factura, el medio de pago (en el expediente: CHEQUE) y el importe. La firman el Contador,
   el Secretario de Hacienda y el Intendente.
2. Auditoría Municipal hace la **intervención concomitante** sobre la orden de pago (en el
   expediente n.º 7550, con la misma numeración que la preventiva). Observaciones del ejemplo:
   la orden la firman las autoridades competentes; Tesorería paga al beneficiario con los medios
   habilitados y rinde dentro de las 48 h; corresponden las retenciones de Ingresos Brutos
   provinciales y Ganancias según los pagos acumulados del mes.
3. **Tesorería** paga a cada beneficiario (cheque o transferencia desde una cuenta del
   municipio), practica las retenciones, entrega el certificado de cada una y agrega el
   **recibo** del proveedor. Con todos los recibos el expediente queda listo para archivar.

Las retenciones no se inventan: cada una (nombre, alícuota y mínimo mensual) la carga Tesorería
en la configuración. El cálculo sigue el criterio de pagos acumulados del mes por proveedor:
retención = (acumulado del mes con este pago − mínimo) × alícuota − lo ya retenido en el mes,
nunca menos de cero ni más que el pago. Tesorería puede cambiar el importe con un motivo (por
ejemplo, un certificado de exclusión del proveedor).

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

from municipal.shared.domain.dinero import IMPORTE_MAXIMO, formatear_pesos, importe


class TesoreriaInvalida(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class Medio(StrEnum):
    CHEQUE = "cheque"
    TRANSFERENCIA = "transferencia"


ETIQUETA_MEDIO: dict[Medio, str] = {
    Medio.CHEQUE: "Cheque",
    Medio.TRANSFERENCIA: "Transferencia",
}


class Etapa(StrEnum):
    """Qué falta después del compromiso de gastos."""

    ORDEN = "orden"
    INTERVENCION = "intervencion"
    PAGO = "pago"
    RECIBOS = "recibos"
    PAGADA = "pagada"


ETIQUETA_ETAPA: dict[Etapa, str] = {
    Etapa.ORDEN: "Falta la orden de pago (Contaduría)",
    Etapa.INTERVENCION: "Falta la intervención concomitante (Auditoría)",
    Etapa.PAGO: "Falta pagar (Tesorería)",
    Etapa.RECIBOS: "Faltan los recibos de los proveedores (Tesorería)",
    Etapa.PAGADA: "Pagado: listo para archivar",
}

LARGO_COMPROBANTE = 40
LARGO_NOMBRE = 120
LARGO_BANCO = 80
LARGO_CUENTA = 40
ALICUOTA_MAXIMA = Decimal("100")
_COMPROBANTE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .\-/]*$")
_CUIT = re.compile(r"^\d{11}$")
_MILES = re.compile(r"^\d{1,3}(\.\d{3})+$")
_CIEN = Decimal("100")


@dataclass(frozen=True, slots=True)
class EstadoLinea:
    pagada: bool
    con_recibo: bool


def etapa_actual(
    *, hay_orden: bool, intervencion_favorable: bool, lineas: list[EstadoLinea]
) -> Etapa:
    """El paso que falta. Una intervención observada vuelve a pedir intervención."""
    if not hay_orden:
        return Etapa.ORDEN
    if not intervencion_favorable:
        return Etapa.INTERVENCION
    if any(not linea.pagada for linea in lineas):
        return Etapa.PAGO
    if any(not linea.con_recibo for linea in lineas):
        return Etapa.RECIBOS
    return Etapa.PAGADA


# --- Lectura de datos --------------------------------------------------------------------------


def _decimal(valor: str | Decimal | int, que: str) -> Decimal:
    if isinstance(valor, (bool, float)):
        raise TesoreriaInvalida(f"{que.capitalize()} no es un número válido.")
    if isinstance(valor, str):
        limpio = valor.strip().replace(" ", "").replace("$", "").replace("%", "")
        if "," in limpio:
            limpio = limpio.replace(".", "").replace(",", ".")
        elif _MILES.match(limpio):
            limpio = limpio.replace(".", "")
        valor = limpio
    try:
        numero = Decimal(valor)
    except (InvalidOperation, ValueError) as exc:
        raise TesoreriaInvalida(f"{que.capitalize()} no es un número válido.") from exc
    if not numero.is_finite():
        raise TesoreriaInvalida(f"{que.capitalize()} no es un número válido.")
    return numero


def leer_monto(valor: str | Decimal | int, que: str, *, cero: bool = True) -> Decimal:
    """Importe en pesos con hasta 2 decimales; cero permitido salvo `cero=False`."""
    numero = _decimal(valor, que)
    if numero != numero.quantize(Decimal("0.01")):
        raise TesoreriaInvalida(f"{que.capitalize()} va con hasta 2 decimales.")
    if numero < 0 or (numero == 0 and not cero):
        raise TesoreriaInvalida(
            f"{que.capitalize()} tiene que ser {'cero o más' if cero else 'mayor que cero'}."
        )
    if numero > IMPORTE_MAXIMO:
        raise TesoreriaInvalida(f"{que.capitalize()} es demasiado grande.")
    return importe(numero)


def leer_alicuota(valor: str | Decimal | int) -> Decimal:
    """Porcentaje mayor que 0 y hasta 100, con hasta 4 decimales («2,5» = 2,5 %)."""
    numero = _decimal(valor, "la alícuota")
    if numero != numero.quantize(Decimal("0.0001")):
        raise TesoreriaInvalida("La alícuota va con hasta 4 decimales (por ejemplo, 2,5).")
    if not 0 < numero <= ALICUOTA_MAXIMA:
        raise TesoreriaInvalida("La alícuota es un porcentaje mayor que 0 y hasta 100.")
    return numero.quantize(Decimal("0.0001"))


def _texto(valor: str | None, que: str, maximo: int, minimo: int = 2) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < minimo:
        raise TesoreriaInvalida(f"Escribí {que}.")
    if len(limpio) > maximo:
        raise TesoreriaInvalida(f"{que.capitalize()} no puede superar {maximo} caracteres.")
    return limpio


def validar_nombre_retencion(valor: str | None) -> str:
    return _texto(valor, "el nombre de la retención", LARGO_NOMBRE, 3)


def validar_organismo(valor: str | None) -> str:
    return _texto(valor, "el organismo que la recauda", LARGO_NOMBRE, 2)


def validar_banco(valor: str | None) -> str:
    return _texto(valor, "el banco", LARGO_BANCO, 2)


def validar_numero_cuenta(valor: str | None) -> str:
    limpio = _texto(valor, "el número de cuenta", LARGO_CUENTA, 3)
    if not _COMPROBANTE.match(limpio):
        raise TesoreriaInvalida(
            "El número de cuenta va con números, letras y guiones (por ejemplo, 617301/2)."
        )
    return limpio


def validar_denominacion(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_NOMBRE:
        raise TesoreriaInvalida(f"La denominación no puede superar {LARGO_NOMBRE} caracteres.")
    return limpio


def validar_comprobante(valor: str | None, medio: Medio) -> str:
    """El número del cheque o el de la transferencia (lo que figura en el comprobante)."""
    que = "el número de cheque" if medio == Medio.CHEQUE else "el número de la transferencia"
    limpio = _texto(valor, que, LARGO_COMPROBANTE, 1)
    if not _COMPROBANTE.match(limpio):
        raise TesoreriaInvalida(f"{que.capitalize()} va con números, letras y guiones.")
    return limpio


def validar_recibo(valor: str | None) -> str:
    limpio = _texto(valor, "el número del recibo", LARGO_COMPROBANTE, 1)
    if not _COMPROBANTE.match(limpio):
        raise TesoreriaInvalida(
            "El número del recibo va con números, letras y guiones (por ejemplo, 0001-00000123)."
        )
    return limpio


def validar_cuit_agente(valor: str | None) -> str:
    """CUIT del municipio como agente de retención: 11 números (vacío si todavía no se cargó)."""
    limpio = (valor or "").replace("-", "").replace(" ", "").strip()
    if limpio and not _CUIT.match(limpio):
        raise TesoreriaInvalida("El CUIT tiene 11 números (por ejemplo, 30-12345678-9).")
    return limpio


def validar_inscripcion_agente(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > 40:
        raise TesoreriaInvalida("El número de agente no puede superar 40 caracteres.")
    return limpio


def leer_medio(valor: str | None) -> Medio:
    try:
        return Medio((valor or "").strip())
    except ValueError as exc:
        raise TesoreriaInvalida("Elegí el medio de pago: cheque o transferencia.") from exc


def formatear_cuit(cuit: str) -> str:
    """`20273500287` → `20-27350028-7`. Si no tiene 11 dígitos se devuelve igual."""
    if not _CUIT.match(cuit or ""):
        return cuit
    return f"{cuit[:2]}-{cuit[2:10]}-{cuit[10]}"


# --- Retenciones -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Retencion:
    """Cálculo de una retención para un pago."""

    base: Decimal  # lo que se paga en este pago
    acumulado_previo: Decimal  # lo pagado al proveedor antes, en el mismo mes
    retenido_previo: Decimal  # lo retenido por esta misma retención, en el mismo mes
    alicuota: Decimal  # porcentaje
    minimo: Decimal  # mínimo no sujeto a retención, mensual
    importe: Decimal


def calcular_retencion(
    *,
    base: Decimal,
    acumulado_previo: Decimal,
    retenido_previo: Decimal,
    alicuota: Decimal,
    minimo: Decimal,
) -> Retencion:
    """(acumulado del mes con este pago − mínimo) × alícuota − lo ya retenido en el mes.

    Nunca menos de cero ni más que el pago. Con mínimo cero es la alícuota sobre el pago.
    """
    acumulado = acumulado_previo + base
    if acumulado <= minimo:
        monto = Decimal("0.00")
    else:
        sujeto = (acumulado - minimo) * alicuota / _CIEN
        monto = (sujeto - retenido_previo).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        monto = max(Decimal("0.00"), min(monto, base))
    return Retencion(
        base=base,
        acumulado_previo=acumulado_previo,
        retenido_previo=retenido_previo,
        alicuota=alicuota,
        minimo=minimo,
        importe=importe(monto),
    )


def exigir_neto(bruto: Decimal, retenciones: Decimal) -> Decimal:
    if retenciones > bruto:
        raise TesoreriaInvalida(
            f"Las retenciones ({formatear_pesos(retenciones)}) superan lo que se paga "
            f"({formatear_pesos(bruto)})."
        )
    return importe(bruto - retenciones)


def numero_certificado(anio: int, numero: int) -> str:
    return f"{numero:06d}/{anio}"
