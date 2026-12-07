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

Las retenciones no se inventan: cada una (nombre y organismo) la carga Tesorería en la
configuración, con **versiones por vigencia**: alícuota, mínimo mensual, base de cálculo y norma
que las respalda, desde una fecha y hasta otra (o sin fin). La legislación cambia seguido: cuando
cambia, se agrega una versión nueva desde la fecha que corresponda y la anterior se cierra el día
antes. Cada pago usa la versión vigente a la fecha del pago y guarda con qué versión se calculó;
una versión ya usada no se modifica (solo se puede cerrar). El cálculo sigue el criterio de
pagos acumulados del mes por proveedor:
retención = (acumulado del mes con este pago − mínimo) × alícuota − lo ya retenido en el mes,
nunca menos de cero ni más que el pago. Tesorería puede cambiar el importe con un motivo (por
ejemplo, un certificado de exclusión del proveedor).

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

from municipal.shared.domain.dinero import IMPORTE_MAXIMO, formatear_pesos, importe
from municipal.shared.domain.tiempo import formatear_fecha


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


# --- Versiones por vigencia --------------------------------------------------------------------


class BaseCalculo(StrEnum):
    """Sobre qué parte de la factura se calcula la retención (la elige cada versión)."""

    TOTAL = "total"  # el total de la factura (lo que manda pagar la orden)
    SIN_IVA = "sin_iva"  # el importe sin IVA (neto gravado + no gravado + exento)
    IVA = "iva"  # solo el IVA de la factura


ETIQUETA_BASE: dict[BaseCalculo, str] = {
    BaseCalculo.TOTAL: "Total de la factura",
    BaseCalculo.SIN_IVA: "Importe sin IVA",
    BaseCalculo.IVA: "Solo el IVA",
}

LARGO_NORMA = 200
LARGO_OBSERVACION = 500


def leer_base(valor: str | None) -> BaseCalculo:
    try:
        return BaseCalculo((valor or "").strip())
    except ValueError as exc:
        raise TesoreriaInvalida(
            "Elegí sobre qué se calcula: total de la factura, importe sin IVA o solo el IVA."
        ) from exc


def validar_norma(valor: str | None) -> str:
    """Norma que respalda la versión (por ejemplo, «Resolución General DGR n.º …»). Opcional."""
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_NORMA:
        raise TesoreriaInvalida(f"La norma no puede superar {LARGO_NORMA} caracteres.")
    return limpio


def validar_observacion(valor: str | None) -> str:
    limpio = (valor or "").strip()
    if len(limpio) > LARGO_OBSERVACION:
        raise TesoreriaInvalida(
            f"Las observaciones no pueden superar {LARGO_OBSERVACION} caracteres."
        )
    return limpio


def pide_importe_sin_iva(bases: list[BaseCalculo]) -> bool:
    return any(b != BaseCalculo.TOTAL for b in bases)


def base_de(base: BaseCalculo, total: Decimal, sin_iva: Decimal | None) -> Decimal:
    """La base de este pago según la versión. Sin el importe sin IVA, se toma el total."""
    if base == BaseCalculo.TOTAL or sin_iva is None:
        return importe(total)
    if base == BaseCalculo.SIN_IVA:
        return importe(sin_iva)
    return importe(total - sin_iva)


def leer_importe_sin_iva(valor: str | None, total: Decimal) -> Decimal:
    numero = leer_monto(valor or "", "el importe sin IVA de la factura", cero=False)
    if numero > total:
        raise TesoreriaInvalida(
            f"El importe sin IVA ({formatear_pesos(numero)}) no puede superar el total de la "
            f"factura ({formatear_pesos(total)})."
        )
    return numero


@dataclass(frozen=True, slots=True)
class Periodo:
    """Vigencia de una versión: desde un día y hasta otro (incluidos), o sin fin."""

    clave: str
    desde: date
    hasta: date | None

    def incluye(self, fecha: date) -> bool:
        return self.desde <= fecha and (self.hasta is None or fecha <= self.hasta)


def texto_periodo(desde: date, hasta: date | None) -> str:
    if hasta is None:
        return f"desde el {formatear_fecha(desde)}"
    return f"del {formatear_fecha(desde)} al {formatear_fecha(hasta)}"


def validar_vigencia(desde: date, hasta: date | None) -> None:
    if hasta is not None and hasta < desde:
        raise TesoreriaInvalida("La fecha «hasta» no puede ser anterior a la fecha «desde».")


def exigir_sin_superposicion(periodos: list[Periodo]) -> None:
    """Dos versiones de la misma retención no pueden valer el mismo día."""
    ordenados = sorted(periodos, key=lambda p: p.desde)
    for anterior, siguiente in zip(ordenados, ordenados[1:], strict=False):
        if anterior.hasta is None or anterior.hasta >= siguiente.desde:
            raise TesoreriaInvalida(
                "Se superpone con la versión "
                f"{texto_periodo(anterior.desde, anterior.hasta)} y la "
                f"{texto_periodo(siguiente.desde, siguiente.hasta)}: dos versiones no pueden "
                "valer el mismo día."
            )


def cierre_de_la_anterior(ultima: Periodo, desde_nueva: date) -> date | None:
    """Al agregar una versión desde `desde_nueva`, la última se cierra el día anterior.

    Devuelve la nueva fecha «hasta» de la última, o None si no hace falta tocarla (ya terminaba
    antes). La nueva versión tiene que empezar después de que empiece la última.
    """
    if desde_nueva <= ultima.desde:
        raise TesoreriaInvalida(
            f"La versión nueva tiene que empezar después del {formatear_fecha(ultima.desde)}, "
            "cuando empieza la última. Para corregir una versión sin uso, editala."
        )
    dia_antes = desde_nueva - timedelta(days=1)
    if ultima.hasta is not None and ultima.hasta <= dia_antes:
        return None
    return dia_antes


def vigente_en(periodos: list[Periodo], fecha: date) -> Periodo | None:
    return next((p for p in periodos if p.incluye(fecha)), None)


def exigir_cubre_pagos(
    periodo: Periodo, primer_pago: date | None, ultimo_pago: date | None
) -> None:
    """Una versión ya usada tiene que seguir valiendo los días de los pagos que la usaron."""
    if primer_pago is None or ultimo_pago is None:
        return
    if not (periodo.incluye(primer_pago) and periodo.incluye(ultimo_pago)):
        raise TesoreriaInvalida(
            f"Hay pagos del {formatear_fecha(primer_pago)} al {formatear_fecha(ultimo_pago)} "
            "calculados con esta versión: tiene que seguir valiendo esos días."
        )
