"""Importes en letras, como los escribe la orden de pago («UN MILLÓN CIENTO VEINTITRÉS MIL
TRESCIENTOS TRES CON 74/100»).

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from decimal import Decimal

from municipal.shared.domain.dinero import importe

_UNIDADES = (
    "",
    "UNO",
    "DOS",
    "TRES",
    "CUATRO",
    "CINCO",
    "SEIS",
    "SIETE",
    "OCHO",
    "NUEVE",
    "DIEZ",
    "ONCE",
    "DOCE",
    "TRECE",
    "CATORCE",
    "QUINCE",
    "DIECISÉIS",
    "DIECISIETE",
    "DIECIOCHO",
    "DIECINUEVE",
    "VEINTE",
    "VEINTIUNO",
    "VEINTIDÓS",
    "VEINTITRÉS",
    "VEINTICUATRO",
    "VEINTICINCO",
    "VEINTISÉIS",
    "VEINTISIETE",
    "VEINTIOCHO",
    "VEINTINUEVE",
)
_DECENAS = (
    "",
    "",
    "",
    "TREINTA",
    "CUARENTA",
    "CINCUENTA",
    "SESENTA",
    "SETENTA",
    "OCHENTA",
    "NOVENTA",
)
_CENTENAS = (
    "",
    "CIENTO",
    "DOSCIENTOS",
    "TRESCIENTOS",
    "CUATROCIENTOS",
    "QUINIENTOS",
    "SEISCIENTOS",
    "SETECIENTOS",
    "OCHOCIENTOS",
    "NOVECIENTOS",
)


def _hasta_999(n: int) -> str:
    """0 < n < 1000. «UNO» termina en «UNO»; quien lo usa delante de «MIL» o «MILLONES» lo
    apocopa a «UN»."""
    if n == 100:
        return "CIEN"
    c, resto = divmod(n, 100)
    partes = [_CENTENAS[c]] if c else []
    if resto < 30:
        if resto:
            partes.append(_UNIDADES[resto])
    else:
        d, u = divmod(resto, 10)
        partes.append(_DECENAS[d] + (f" Y {_UNIDADES[u]}" if u else ""))
    return " ".join(partes)


def _apocopar(texto: str) -> str:
    """«VEINTIUNO MIL» → «VEINTIÚN MIL», «UNO MILLONES» → «UN MILLONES»."""
    if texto.endswith("VEINTIUNO"):
        return texto[: -len("VEINTIUNO")] + "VEINTIÚN"
    if texto.endswith("UNO"):
        return texto[:-3] + "UN"
    return texto


def _hasta_millon(n: int) -> str:
    """0 ≤ n < 1.000.000."""
    if n == 0:
        return ""
    miles, resto = divmod(n, 1000)
    partes = []
    if miles == 1:
        partes.append("MIL")
    elif miles:
        partes.append(f"{_apocopar(_hasta_999(miles))} MIL")
    if resto:
        partes.append(_hasta_999(resto))
    return " ".join(partes)


def entero_en_letras(n: int) -> str:
    if n < 0:
        raise ValueError("Solo números positivos")
    if n == 0:
        return "CERO"
    if n >= 10**12:
        raise ValueError("Número demasiado grande para escribirlo en letras")
    millones, resto = divmod(n, 1_000_000)
    partes = []
    if millones == 1:
        partes.append("UN MILLÓN")
    elif millones:
        partes.append(f"{_apocopar(_hasta_millon(millones))} MILLONES")
    if resto:
        partes.append(_hasta_millon(resto))
    return " ".join(partes)


def pesos_en_letras(valor: Decimal) -> str:
    """`Decimal("1123303.74")` → «UN MILLÓN CIENTO VEINTITRÉS MIL TRESCIENTOS TRES CON 74/100»."""
    monto = importe(valor)
    if monto < 0:
        raise ValueError("Solo importes positivos")
    entero = int(monto)
    centavos = int((monto - entero) * 100)
    return f"{entero_en_letras(entero)} CON {centavos:02d}/100"
