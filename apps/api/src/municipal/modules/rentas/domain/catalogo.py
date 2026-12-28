"""Qué valores fija la Ordenanza Tributaria Anual (OTA) y cómo se leen los que se cargan.

Cada valor es de un concepto (por ejemplo, «Categoría B, por mes») y de una norma (la OTA de un año
o un decreto que actualiza la UTM). A una fecha rige, para cada concepto, el de la última norma
que lo trae y ya empezó a regir.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID

_MILES = re.compile(r"^\d{1,3}(\.\d{3})+$")
VALOR_MAXIMO = Decimal("9999999999.99")
LARGO_NOMBRE_NORMA = 120
LARGO_ARTICULO = 20


class RentasInvalida(ValueError):
    """Dato o cálculo que no corresponde. El mensaje es para el usuario."""


class TipoValor(StrEnum):
    UTM = "utm"
    PORCENTAJE = "porcentaje"
    PESOS = "pesos"
    CANTIDAD = "cantidad"


GRUPOS: dict[str, str] = {
    "generales": "UTM y redondeo",
    "inmuebles": "Servicios sobre inmuebles",
    "comercio": "Comercio, industria y servicios",
    "bonificaciones": "Bonificaciones",
    "intereses": "Intereses",
    "planes": "Planes de pago",
    "ambulante": "Venta ambulante y kioscos",
    "publicidad": "Publicidad y propaganda",
    "espectaculos": "Espectáculos",
    "espacio_publico": "Uso de espacios públicos",
    "via_publica": "Trabajos en la vía pública",
    "electricas": "Instalaciones eléctricas",
    "antenas": "Antenas",
    "construccion": "Construcción",
    "arbolado": "Arbolado",
    "administrativos": "Servicios administrativos",
    "funerarios": "Servicios funerarios y cementerios",
    "multas": "Multas",
}

# Los que se liquidan con la calculadora de aranceles: valor por cantidades.
GRUPOS_ARANCEL = frozenset(
    {
        "ambulante",
        "publicidad",
        "espectaculos",
        "espacio_publico",
        "via_publica",
        "electricas",
        "antenas",
        "construccion",
        "arbolado",
        "administrativos",
        "funerarios",
    }
)


# Aranceles por m² con metros exentos si es la primera y única vivienda familiar (OTA 2027,
# artículo 42) y el valor que dice cuántos.
METROS_EXENTOS = {"obra:privada": "obra:vivienda_exenta"}


def es_arancel(grupo: str, tipo: str) -> bool:
    """Si se liquida solo. Una cantidad (los m² exentos) es un dato de otro arancel."""
    return grupo in GRUPOS_ARANCEL and tipo != TipoValor.CANTIDAD.value


class ModoCantidad(StrEnum):
    ENTERA = "entera"  # meses, árboles, viajes
    FRACCION = "fraccion"  # «por m² o fracción»: se cuenta el entero siguiente
    EXACTA = "exacta"  # metros lineales, con decimales
    PESOS = "pesos"  # importe sobre el que se aplica un porcentaje


_MARCAS = {"#": ModoCantidad.ENTERA, "^": ModoCantidad.FRACCION, "$": ModoCantidad.PESOS}


@dataclass(frozen=True, slots=True)
class Multiplicador:
    nombre: str
    modo: ModoCantidad


def leer_multiplicadores(texto: str) -> list[Multiplicador]:
    """«Metros cuadrados^|Meses#» → los datos que pide la calculadora para ese arancel."""
    partes = [p.strip() for p in texto.split("|") if p.strip()]
    return [
        Multiplicador(p[:-1], _MARCAS[p[-1]])
        if p[-1] in _MARCAS
        else Multiplicador(p, ModoCantidad.EXACTA)
        for p in partes
    ]


def leer_numero(valor: str, que: str, decimales: int = 2) -> Decimal:
    """Lee «1.234,56», «1.500» (punto de miles) o «1234.56». No acepta negativos."""
    limpio = valor.strip().replace(" ", "").replace("$", "").replace("%", "")
    if "," in limpio:
        limpio = limpio.replace(".", "").replace(",", ".")
    elif _MILES.match(limpio):
        limpio = limpio.replace(".", "")
    try:
        n = Decimal(limpio)
    except InvalidOperation as exc:
        raise RentasInvalida(f"{que}: escribí un número.") from exc
    if not n.is_finite() or n < 0 or n > VALOR_MAXIMO:
        raise RentasInvalida(f"{que}: el número no es válido.")
    unidad = Decimal(1).scaleb(-decimales)
    if n != n.quantize(unidad):
        aclaracion = f"va con hasta {decimales} decimales" if decimales else "va sin decimales"
        raise RentasInvalida(f"{que}: {aclaracion}.")
    return n.quantize(unidad)


def validar_valor(codigo: str, tipo: TipoValor, texto: str) -> Decimal:
    n = leer_numero(texto, "El valor", 0 if tipo is TipoValor.CANTIDAD else 2)
    if tipo is TipoValor.PORCENTAJE and n > 100:
        raise RentasInvalida("El porcentaje va de 0 a 100.")
    if codigo in ("utm", "redondeo") and n <= 0:
        raise RentasInvalida("Este valor tiene que ser mayor que cero.")
    return n


@dataclass(frozen=True, slots=True)
class ValorCargado:
    codigo: str
    valor: Decimal
    articulo: str
    norma_id: UUID
    norma: str
    vigente_desde: date


def vigentes(cargados: Iterable[ValorCargado], fecha: date) -> dict[str, ValorCargado]:
    """El valor de cada concepto que rige en la fecha."""
    resultado: dict[str, ValorCargado] = {}
    for v in cargados:
        if v.vigente_desde > fecha:
            continue
        actual = resultado.get(v.codigo)
        if actual is None or v.vigente_desde > actual.vigente_desde:
            resultado[v.codigo] = v
    return resultado
