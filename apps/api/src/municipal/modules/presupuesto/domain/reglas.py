"""Reglas de la preparación del presupuesto (anteproyecto).

Circuito tomado del módulo Contable de suite-tarjeta (ver ``docs/presupuesto.md``):

1. Hacienda abre un ejercicio (por ejemplo 2027) y fija la pauta general de aumento.
2. Cada sector carga sus **necesidades** (un pedido por requerimiento) y las envía a Hacienda.
   Hacienda las aprueba asignándoles una partida o las devuelve con un motivo.
3. Cada sector revisa su **proyección**: una línea por partida habilitada para el sector. La base
   es el crédito vigente del año anterior por la pauta (solo partidas directas: la ejecución de las
   compartidas existe consolidada, sin apertura por sector). A la base se le suman las necesidades
   aprobadas. El sector puede reemplazar la base por un monto propio justificado.
4. El sector envía su proyección; Hacienda la aprueba o la devuelve con un motivo.
5. Hacienda consolida, cierra y versiona el anteproyecto. Puede reabrirlo; queda registrado.

El relevamiento de necesidades es información para formular el presupuesto: no autoriza gastos.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from municipal.shared.domain.dinero import ImporteInvalido, importe


class PresupuestoInvalido(ValueError):
    """Un dato o una acción no cumple las reglas. El mensaje es para el usuario."""


ANIO_MINIMO = 2025
ANIO_MAXIMO = 2100
PAUTA_MAXIMA = Decimal("1000")
LARGO_TEXTO_CORTO = 240
LARGO_TEXTO_LARGO = 4000
LARGO_MOTIVO = 1000


class EstadoEjercicio(StrEnum):
    PREPARACION = "preparacion"
    CERRADO = "cerrado"


class EstadoNecesidad(StrEnum):
    BORRADOR = "borrador"
    ENVIADA = "enviada"
    APROBADA = "aprobada"
    DEVUELTA = "devuelta"
    ANULADA = "anulada"


class EstadoSector(StrEnum):
    """Estado de la proyección de un sector en un ejercicio."""

    SIN_CARGA = "sin_carga"
    BORRADOR = "borrador"
    ENVIADA = "enviada"
    APROBADA = "aprobada"
    DEVUELTA = "devuelta"


class Prioridad(StrEnum):
    ALTA = "alta"
    MEDIA = "media"
    BAJA = "baja"


class Metodo(StrEnum):
    """Cómo se obtiene la base de una línea de proyección."""

    HISTORICO = "historico"  # crédito vigente del año anterior por la pauta
    PROPIO = "propio"  # monto cargado por el sector, con justificación


class Categoria(StrEnum):
    TIPO = "tipo"
    RUBRO = "rubro"
    UNIDAD = "unidad"
    FRECUENCIA = "frecuencia"


ETIQUETA_NECESIDAD = {
    EstadoNecesidad.BORRADOR: "Borrador",
    EstadoNecesidad.ENVIADA: "Enviada a Hacienda",
    EstadoNecesidad.APROBADA: "Aprobada por Hacienda",
    EstadoNecesidad.DEVUELTA: "Devuelta para corregir",
    EstadoNecesidad.ANULADA: "Anulada",
}
ETIQUETA_SECTOR = {
    EstadoSector.SIN_CARGA: "Sin carga",
    EstadoSector.BORRADOR: "En preparación",
    EstadoSector.ENVIADA: "Enviada a Hacienda",
    EstadoSector.APROBADA: "Aprobada por Hacienda",
    EstadoSector.DEVUELTA: "Devuelta para corregir",
}
ETIQUETA_EJERCICIO = {
    EstadoEjercicio.PREPARACION: "En preparación",
    EstadoEjercicio.CERRADO: "Cerrado",
}
ETIQUETA_PRIORIDAD = {Prioridad.ALTA: "Alta", Prioridad.MEDIA: "Media", Prioridad.BAJA: "Baja"}
ETIQUETA_METODO = {
    Metodo.HISTORICO: "Histórico con pauta",
    Metodo.PROPIO: "Monto propio",
}
ETIQUETA_CATEGORIA = {
    Categoria.TIPO: "Tipos de necesidad",
    Categoria.RUBRO: "Rubros",
    Categoria.UNIDAD: "Unidades de medida",
    Categoria.FRECUENCIA: "Frecuencias",
}

# El sector edita sus necesidades solo en estos estados.
NECESIDAD_EDITABLE = frozenset({EstadoNecesidad.BORRADOR, EstadoNecesidad.DEVUELTA})
# El sector edita su proyección solo en estos estados.
SECTOR_EDITABLE = frozenset({EstadoSector.SIN_CARGA, EstadoSector.BORRADOR, EstadoSector.DEVUELTA})


def texto(valor: str | None) -> str:
    return " ".join((valor or "").split())


def texto_largo(valor: str | None, que: str, largo: int = LARGO_TEXTO_LARGO) -> str:
    """Texto con saltos de línea conservados; recorta espacios de los extremos."""
    limpio = (valor or "").strip()
    if len(limpio) > largo:
        raise PresupuestoInvalido(f"{que} no puede superar {largo} caracteres.")
    return limpio


def texto_corto(valor: str | None, que: str, largo: int = LARGO_TEXTO_CORTO) -> str:
    limpio = texto(valor)
    if len(limpio) > largo:
        raise PresupuestoInvalido(f"{que} no puede superar {largo} caracteres.")
    return limpio


def motivo_obligatorio(valor: str | None, que: str) -> str:
    limpio = texto_largo(valor, que, LARGO_MOTIVO)
    if len(limpio) < 3:
        raise PresupuestoInvalido(f"Escribí {que}.")
    return limpio


def validar_anio(anio: int) -> int:
    if not ANIO_MINIMO <= anio <= ANIO_MAXIMO:
        raise PresupuestoInvalido(
            f"El ejercicio debe ser un año entre {ANIO_MINIMO} y {ANIO_MAXIMO}."
        )
    return anio


def validar_pauta(pauta: Decimal) -> Decimal:
    if not pauta.is_finite() or pauta < 0 or pauta > PAUTA_MAXIMA:
        raise PresupuestoInvalido("La pauta debe estar entre 0 % y 1000 %.")
    return pauta.quantize(Decimal("0.01"))


def monto(valor: Decimal, que: str) -> Decimal:
    try:
        resultado = importe(valor)
    except ImporteInvalido as exc:
        raise PresupuestoInvalido(f"{que} no es un importe válido.") from exc
    if resultado < 0:
        raise PresupuestoInvalido(f"{que} no puede ser negativo.")
    return resultado


def sugerido(base_anterior: Decimal, pauta: Decimal) -> Decimal:
    """Base histórica por la pauta general, redondeada al centavo."""
    return importe(base_anterior * (Decimal(1) + pauta / Decimal(100)))


def variacion_porcentual(actual: Decimal, base: Decimal) -> Decimal | None:
    """Variación de ``actual`` respecto de ``base``, en %. Sin base no hay porcentaje."""
    if base <= 0:
        return None
    return ((actual / base - Decimal(1)) * Decimal(100)).quantize(Decimal("0.01"))


@dataclass(frozen=True, slots=True)
class Costo:
    cantidad_anual: Decimal
    total: Decimal


def calcular_costo(
    cantidad: Decimal,
    costo_unitario: Decimal,
    multiplicador: Decimal,
    total_manual: Decimal | None = None,
    motivo_manual: str = "",
) -> Costo:
    """Cantidad × frecuencia (veces por año) × costo unitario.

    Ejemplo: 200 litros mensuales a $ 1.500 = 200 × 12 × 1.500 = $ 3.600.000 por año.
    El total se puede reemplazar por uno excepcional, siempre con motivo.
    """
    if cantidad < 0:
        raise PresupuestoInvalido("La cantidad no puede ser negativa.")
    if multiplicador <= 0:
        raise PresupuestoInvalido("La frecuencia elegida no tiene una cantidad de veces por año.")
    unitario = monto(costo_unitario, "El costo unitario")
    cantidad_anual = (cantidad * multiplicador).quantize(Decimal("0.01"))
    if total_manual is None:
        return Costo(cantidad_anual, monto(cantidad_anual * unitario, "El costo total"))
    if len(texto(motivo_manual)) < 3:
        raise PresupuestoInvalido(
            "Explicá por qué el costo total no es cantidad por costo unitario."
        )
    return Costo(cantidad_anual, monto(total_manual, "El costo total"))


def puede_enviar_necesidad(estado: EstadoNecesidad) -> bool:
    return estado in NECESIDAD_EDITABLE


def puede_revisar_necesidad(estado: EstadoNecesidad) -> bool:
    return estado is EstadoNecesidad.ENVIADA
