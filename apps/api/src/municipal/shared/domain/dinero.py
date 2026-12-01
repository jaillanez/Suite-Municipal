"""Importes en pesos argentinos.

Todo importe es `Decimal` con 2 decimales y redondeo comercial (mitad hacia arriba). Nunca `float`:
0,1 + 0,2 en binario no da 0,3 y en presupuesto o tesorería una diferencia de un centavo descuadra
una conciliación. En la base, los importes son `NUMERIC(18, 2)` (ver `infrastructure/tipos.py`).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENTAVO = Decimal("0.01")

# 18 dígitos en total, 2 decimales: hasta 9.999.999.999.999.999,99.
IMPORTE_MAXIMO = Decimal("9999999999999999.99")


class ImporteInvalido(ValueError):
    """El valor no representa un importe válido."""


def importe(valor: Decimal | int | str) -> Decimal:
    """Normaliza un valor a importe en pesos con 2 decimales.

    Acepta `Decimal`, `int` o texto con punto decimal ("1234.5"). Rechaza `float` para que nadie
    introduzca errores de precisión por accidente, y rechaza `bool`, NaN e infinitos.
    """
    if isinstance(valor, (bool, float)):
        raise ImporteInvalido("Los importes no se aceptan como float; usar Decimal o texto")
    try:
        numero = Decimal(valor)
    except (InvalidOperation, ValueError) as exc:
        raise ImporteInvalido(f"Importe inválido: {valor!r}") from exc
    if not numero.is_finite():
        raise ImporteInvalido("El importe debe ser un número finito")
    redondeado = numero.quantize(CENTAVO, rounding=ROUND_HALF_UP)
    if abs(redondeado) > IMPORTE_MAXIMO:
        raise ImporteInvalido("El importe excede el máximo admitido")
    return redondeado


def formatear_pesos(valor: Decimal) -> str:
    """Formato para mostrar: `$ 1.234.567,89` (negativos: `-$ 1.234,00`)."""
    normalizado = importe(valor)
    signo = "-" if normalizado < 0 else ""
    entero, decimales = f"{abs(normalizado):.2f}".split(".")
    con_miles = f"{int(entero):,}".replace(",", ".")
    return f"{signo}$ {con_miles},{decimales}"
