"""Reglas del libro banco y de la conciliación bancaria (etapa 12).

Cada cuenta del municipio (las que Tesorería carga en su configuración) tiene su **libro banco**:
un saldo inicial a una fecha y, desde ahí, los movimientos. El saldo inicial es el que informa el
banco ese día; los cheques emitidos antes y todavía no debitados se cargan como movimientos
(«cheque emitido antes del sistema») y los depósitos en tránsito como depósitos, para que el libro
arranque con su saldo real y la primera conciliación cierre. Los pagos de Tesorería (cheque o
transferencia) entran solos como egreso, por el neto pagado; los depósitos de caja entran solos
como ingreso. El resto lo carga Tesorería a mano: transferencias recibidas (por ejemplo, el cobro
de tasas por transferencia), créditos y débitos del banco y transferencias entre cuentas.

La **conciliación** compara el libro con el extracto del banco de un período. Los extractos hoy
llegan por correo: Tesorería copia sus renglones (o pega/sube el archivo en columnas) y el sistema
propone qué renglón corresponde a qué movimiento (mismo importe, mismo número de comprobante o
fecha cercana). Lo que está en el extracto y no en el libro (comisiones, impuestos, intereses) se
registra en el libro desde el mismo renglón. Lo que está en el libro y no en el extracto queda
como partida pendiente (cheques no debitados, depósitos en tránsito). Se cierra cuando todos los
renglones están conciliados y saldo del libro − ingresos pendientes + egresos pendientes = saldo
del extracto.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from municipal.shared.domain.dinero import IMPORTE_MAXIMO, importe


class BancoInvalido(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class Sentido(StrEnum):
    INGRESO = "ingreso"
    EGRESO = "egreso"


class Tipo(StrEnum):
    TRANSFERENCIA_RECIBIDA = "transferencia_recibida"
    DEPOSITO = "deposito"
    CREDITO_BANCARIO = "credito_bancario"
    PAGO = "pago"
    DEBITO_BANCARIO = "debito_bancario"
    TRANSFERENCIA_SALIDA = "transferencia_salida"
    TRANSFERENCIA_ENTRADA = "transferencia_entrada"
    CHEQUE_ANTERIOR = "cheque_anterior"


SENTIDO: dict[Tipo, Sentido] = {
    Tipo.TRANSFERENCIA_RECIBIDA: Sentido.INGRESO,
    Tipo.DEPOSITO: Sentido.INGRESO,
    Tipo.CREDITO_BANCARIO: Sentido.INGRESO,
    Tipo.PAGO: Sentido.EGRESO,
    Tipo.DEBITO_BANCARIO: Sentido.EGRESO,
    Tipo.TRANSFERENCIA_SALIDA: Sentido.EGRESO,
    Tipo.TRANSFERENCIA_ENTRADA: Sentido.INGRESO,
    Tipo.CHEQUE_ANTERIOR: Sentido.EGRESO,
}

ETIQUETA_TIPO: dict[Tipo, str] = {
    Tipo.TRANSFERENCIA_RECIBIDA: "Transferencia recibida",
    Tipo.DEPOSITO: "Depósito",
    Tipo.CREDITO_BANCARIO: "Crédito del banco",
    Tipo.PAGO: "Pago a proveedor",
    Tipo.DEBITO_BANCARIO: "Débito del banco",
    Tipo.TRANSFERENCIA_SALIDA: "Transferencia a otra cuenta del municipio",
    Tipo.TRANSFERENCIA_ENTRADA: "Transferencia desde otra cuenta del municipio",
    Tipo.CHEQUE_ANTERIOR: "Cheque emitido antes del sistema, sin debitar",
}

# Los que Tesorería carga a mano en el libro (los pagos y los depósitos de caja entran solos; la
# transferencia entre cuentas se carga con su propio formulario y genera los dos movimientos).
TIPOS_MANUALES = (
    Tipo.TRANSFERENCIA_RECIBIDA,
    Tipo.DEPOSITO,
    Tipo.CREDITO_BANCARIO,
    Tipo.DEBITO_BANCARIO,
    Tipo.CHEQUE_ANTERIOR,
)


class Origen(StrEnum):
    MANUAL = "manual"
    PAGO = "pago"
    CAJA = "caja"
    EXTRACTO = "extracto"
    TRANSFERENCIA = "transferencia"


LARGO_CONCEPTO = 200
LARGO_COMPROBANTE = 40
MAXIMO_RENGLONES = 3000
TOLERANCIA_MAXIMA = 60
_COMPROBANTE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .\-/#]*$")
_MILES = re.compile(r"^-?\d{1,3}(\.\d{3})+$")


def leer_tipo_manual(valor: str | None) -> Tipo:
    try:
        tipo = Tipo((valor or "").strip())
    except ValueError as exc:
        raise BancoInvalido("Elegí el tipo de movimiento.") from exc
    if tipo not in TIPOS_MANUALES:
        raise BancoInvalido("Ese movimiento no se carga a mano.")
    return tipo


def validar_concepto(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < 3:
        raise BancoInvalido(
            "Escribí el concepto (por ejemplo, «Comisión mantenimiento de cuenta»)."
        )
    if len(limpio) > LARGO_CONCEPTO:
        raise BancoInvalido(f"El concepto no puede superar {LARGO_CONCEPTO} caracteres.")
    return limpio


def validar_comprobante(valor: str | None) -> str:
    """Número de la boleta, transferencia u operación. Opcional."""
    limpio = " ".join((valor or "").split())
    if not limpio:
        return ""
    if len(limpio) > LARGO_COMPROBANTE:
        raise BancoInvalido(f"El comprobante no puede superar {LARGO_COMPROBANTE} caracteres.")
    if not _COMPROBANTE.match(limpio):
        raise BancoInvalido("El comprobante va con números, letras y guiones.")
    return limpio


def _numero(valor: str | Decimal | int, que: str) -> Decimal:
    if isinstance(valor, (bool, float)):
        raise BancoInvalido(f"{que.capitalize()} no es un número válido.")
    if isinstance(valor, str):
        limpio = valor.strip().replace(" ", "").replace("$", "").replace(" ", "")
        negativo = False
        if limpio.startswith("(") and limpio.endswith(")"):
            limpio, negativo = limpio[1:-1], True
        if "," in limpio:
            limpio = limpio.replace(".", "").replace(",", ".")
        elif _MILES.match(limpio):
            limpio = limpio.replace(".", "")
        valor = f"-{limpio}" if negativo else limpio
    try:
        numero = Decimal(valor)
    except (InvalidOperation, ValueError) as exc:
        raise BancoInvalido(f"{que.capitalize()} no es un número válido.") from exc
    if not numero.is_finite():
        raise BancoInvalido(f"{que.capitalize()} no es un número válido.")
    if numero != numero.quantize(Decimal("0.01")):
        raise BancoInvalido(f"{que.capitalize()} va con hasta 2 decimales.")
    if abs(numero) > IMPORTE_MAXIMO:
        raise BancoInvalido(f"{que.capitalize()} es demasiado grande.")
    return importe(numero)


def leer_importe(valor: str | Decimal | int, que: str = "el importe") -> Decimal:
    """Mayor que cero. Acepta «1.234,56», «1234,56» o «1234.56»."""
    numero = _numero(valor, que)
    if numero <= 0:
        raise BancoInvalido(f"{que.capitalize()} tiene que ser mayor que cero.")
    return numero


def leer_saldo(valor: str | Decimal | int, que: str = "el saldo") -> Decimal:
    """Puede ser negativo (cuenta en descubierto) o cero."""
    return _numero(valor, que)


def leer_importe_firmado(valor: str | Decimal | int, que: str = "el importe") -> Decimal:
    """Renglón del extracto: positivo = crédito (entra plata), negativo = débito. Nunca cero."""
    numero = _numero(valor, que)
    if numero == 0:
        raise BancoInvalido(f"{que.capitalize()} no puede ser cero.")
    return numero


def con_signo(sentido: Sentido | str, monto: Decimal) -> Decimal:
    return monto if Sentido(sentido) == Sentido.INGRESO else -monto


def leer_tolerancia(valor: int) -> int:
    if isinstance(valor, bool) or not 0 <= valor <= TOLERANCIA_MAXIMA:
        raise BancoInvalido(f"Los días de tolerancia van de 0 a {TOLERANCIA_MAXIMA}.")
    return valor


def validar_periodo(desde: date, hasta: date, hoy: date) -> None:
    if hasta < desde:
        raise BancoInvalido("La fecha «hasta» no puede ser anterior a «desde».")
    if hasta > hoy:
        raise BancoInvalido("El extracto no puede terminar después de hoy.")
    if (hasta - desde).days > 366:
        raise BancoInvalido("El período del extracto no puede superar un año.")


# --- Lectura del extracto en columnas ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RenglonLeido:
    fecha: date
    concepto: str
    comprobante: str
    importe: Decimal  # con signo


_COLUMNAS = {
    "fecha": ("fecha", "fecha mov", "fecha movimiento", "fecha operacion", "fecha valor"),
    "concepto": ("concepto", "descripcion", "detalle", "movimiento", "leyenda"),
    "comprobante": (
        "comprobante",
        "referencia",
        "numero",
        "nro",
        "n",
        "nro comprobante",
        "numero de comprobante",
        "cheque",
    ),
    "importe": ("importe", "monto"),
    "debito": ("debito", "debitos", "debe"),
    "credito": ("credito", "creditos", "haber"),
}


def _normalizar(encabezado: str) -> str:
    sin_tildes = "".join(
        c
        for c in unicodedata.normalize("NFD", encabezado.strip().lower())
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", sin_tildes).split())


def _fecha(valor: str) -> date:
    limpio = valor.strip()
    for formato in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(limpio, formato).date()
        except ValueError:
            continue
    raise BancoInvalido(f"La fecha «{limpio[:20]}» no es válida (usá dd/mm/aaaa).")


def leer_extracto(texto: str) -> list[RenglonLeido]:
    """Lee renglones de un extracto en columnas (copiado de una planilla o un archivo CSV).

    La primera fila tiene los nombres de las columnas: «Fecha», «Concepto» (o «Descripción»),
    «Comprobante» (opcional) y «Importe» (con signo) o «Débito» y «Crédito». Separador: punto y
    coma, tabulación o coma. Si una fila está mal, se informa cuál y no se carga nada.
    """
    contenido = (texto or "").strip().lstrip("﻿")
    if not contenido:
        raise BancoInvalido("Pegá o subí los renglones del extracto.")
    primera = contenido.splitlines()[0]
    separador = max(("\t", ";", ","), key=primera.count)
    if primera.count(separador) == 0:
        raise BancoInvalido(
            "No se reconocen las columnas: la primera fila tiene que tener los títulos "
            "(Fecha; Concepto; Comprobante; Importe)."
        )
    filas = list(csv.reader(io.StringIO(contenido), delimiter=separador))
    titulos = [_normalizar(t) for t in filas[0]]
    indice: dict[str, int] = {}
    for clave, nombres in _COLUMNAS.items():
        for i, t in enumerate(titulos):
            if t in nombres and clave not in indice:
                indice[clave] = i
                break
    if "fecha" not in indice:
        raise BancoInvalido("Falta la columna «Fecha» en la primera fila.")
    con_importe = "importe" in indice
    if not con_importe and not ("debito" in indice and "credito" in indice):
        raise BancoInvalido(
            "Falta la columna «Importe» (con signo) o las columnas «Débito» y «Crédito»."
        )
    salida: list[RenglonLeido] = []
    for n, fila in enumerate(filas[1:], start=2):
        if not any(c.strip() for c in fila):
            continue

        def celda(clave: str, fila: list[str] = fila) -> str:
            i = indice.get(clave)
            return fila[i].strip() if i is not None and i < len(fila) else ""

        try:
            fecha = _fecha(celda("fecha"))
            if con_importe:
                monto = leer_importe_firmado(celda("importe"))
            else:
                debito = celda("debito")
                credito = celda("credito")
                d = abs(_numero(debito, "el débito")) if debito else Decimal("0.00")
                c = abs(_numero(credito, "el crédito")) if credito else Decimal("0.00")
                if (d == 0) == (c == 0):
                    raise BancoInvalido("Cada fila lleva un débito o un crédito (uno solo).")
                monto = c if c else -d
            concepto = " ".join(celda("concepto").split())[:LARGO_CONCEPTO] or "Sin concepto"
            comp = " ".join(celda("comprobante").split())[:LARGO_COMPROBANTE]
            if comp and not _COMPROBANTE.match(comp):
                comp = re.sub(r"[^0-9A-Za-z .\-/#]", "", comp).strip()
        except BancoInvalido as exc:
            raise BancoInvalido(f"Fila {n}: {exc}") from exc
        salida.append(RenglonLeido(fecha, concepto, comp, monto))
        if len(salida) > MAXIMO_RENGLONES:
            raise BancoInvalido(f"Se pueden cargar hasta {MAXIMO_RENGLONES} renglones por vez.")
    if not salida:
        raise BancoInvalido("No hay renglones debajo de los títulos.")
    return salida


# --- Conciliación ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Candidato:
    """Movimiento del libro o renglón del extracto, para emparejar."""

    id: object
    fecha: date
    importe: Decimal  # con signo
    comprobante: str


def _solo_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto).lstrip("0")


def mismo_comprobante(a: str, b: str) -> bool:
    """«Cheque 00012345» y «12345» son el mismo número."""
    da, db = _solo_digitos(a), _solo_digitos(b)
    return bool(da) and da == db


def proponer_pares(
    renglones: list[Candidato], movimientos: list[Candidato], tolerancia_dias: int
) -> list[tuple[object, object]]:
    """Pares (renglón, movimiento) sin ambigüedad.

    Para cada renglón, los movimientos libres con el mismo importe (con signo) y fecha a no más de
    `tolerancia_dias`. Si uno solo tiene el mismo número de comprobante, va ese; si no, solo si hay
    un único candidato. Lo ambiguo queda para que Tesorería elija.
    """
    usados: set[object] = set()
    pares: list[tuple[object, object]] = []
    for r in sorted(renglones, key=lambda x: (x.fecha, str(x.id))):
        candidatos = [
            m
            for m in movimientos
            if m.id not in usados
            and m.importe == r.importe
            and abs((m.fecha - r.fecha).days) <= tolerancia_dias
        ]
        if not candidatos:
            continue
        por_numero = [m for m in candidatos if mismo_comprobante(m.comprobante, r.comprobante)]
        elegido = None
        if len(por_numero) == 1:
            elegido = por_numero[0]
        elif len(candidatos) == 1 and not por_numero:
            elegido = candidatos[0]
        if elegido is not None:
            usados.add(elegido.id)
            pares.append((r.id, elegido.id))
    return pares


@dataclass(frozen=True, slots=True)
class Resumen:
    """Saldo del libro − ingresos pendientes + egresos pendientes = saldo del extracto."""

    saldo_libro: Decimal
    ingresos_pendientes: Decimal  # en el libro, todavía no en el banco (depósitos en tránsito)
    egresos_pendientes: Decimal  # en el libro, todavía no en el banco (cheques no debitados)
    saldo_ajustado: Decimal
    saldo_extracto: Decimal
    diferencia: Decimal
    renglones_extracto: Decimal  # saldo inicial + renglones del extracto
    extracto_cuadra: bool  # saldo inicial del extracto + renglones = saldo final

    @property
    def concilia(self) -> bool:
        return self.diferencia == 0 and self.extracto_cuadra


def resumir(
    *,
    saldo_libro: Decimal,
    ingresos_pendientes: Decimal,
    egresos_pendientes: Decimal,
    saldo_inicial_extracto: Decimal,
    suma_renglones: Decimal,
    saldo_final_extracto: Decimal,
) -> Resumen:
    ajustado = importe(saldo_libro - ingresos_pendientes + egresos_pendientes)
    calculado = importe(saldo_inicial_extracto + suma_renglones)
    return Resumen(
        saldo_libro=importe(saldo_libro),
        ingresos_pendientes=importe(ingresos_pendientes),
        egresos_pendientes=importe(egresos_pendientes),
        saldo_ajustado=ajustado,
        saldo_extracto=importe(saldo_final_extracto),
        diferencia=importe(saldo_final_extracto - ajustado),
        renglones_extracto=calculado,
        extracto_cuadra=calculado == importe(saldo_final_extracto),
    )
