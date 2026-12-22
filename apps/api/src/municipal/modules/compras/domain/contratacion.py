"""Tipos de contratación: topes, mínimo de presupuestos, pliegos, garantías y pedidos repetidos.

Los valores los carga el municipio, cada uno con la fecha desde la que rige. Sin valores cargados no
se controla nada: el sistema no trae montos ni plazos de fábrica, porque salen de la norma vigente.
La norma se escribe con cada valor.

Una compra se rige por los valores vigentes el día en que Compras eligió el tipo.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from municipal.modules.compras.domain.reglas import (
    MAX_PRESUPUESTOS,
    CompraInvalida,
    _decimal,
    texto,
)
from municipal.shared.domain.dinero import IMPORTE_MAXIMO, formatear_pesos, importe
from municipal.shared.domain.tiempo import formatear_fecha

MAX_DIAS_REPETIDOS = 365
MAX_PLIEGOS = 10  # tope técnico: el pliego y sus aclaraciones
LARGO_DESCRIPCION_PLIEGO = 120
LARGO_INSTRUMENTO = 200
LARGO_NORMA = 120


class ClaseGarantia(StrEnum):
    OFERTA = "oferta"
    CUMPLIMIENTO = "cumplimiento"


ETIQUETA_GARANTIA: dict[ClaseGarantia, str] = {
    ClaseGarantia.OFERTA: "De mantenimiento de oferta",
    ClaseGarantia.CUMPLIMIENTO: "De cumplimiento del contrato",
}


@dataclass(frozen=True, slots=True)
class Regla:
    """Lo que exige un tipo desde una fecha. Tope vacío y sin «cualquier importe»: no se controla
    el importe ni se sugiere el tipo."""

    vigente_desde: date
    tope: Decimal | None = None
    sin_tope: bool = False
    minimo_presupuestos: int | None = None
    lleva_pliego: bool = False
    garantia_oferta: bool = False
    garantia_oferta_pct: Decimal | None = None
    garantia_cumplimiento: bool = False
    garantia_cumplimiento_pct: Decimal | None = None
    norma: str = ""  # de dónde salen los valores
    impide_adjudicar: bool = False  # si no se cumple algo; si no, alcanza con un motivo

    @property
    def controla_importe(self) -> bool:
        return self.sin_tope or self.tope is not None


@dataclass(frozen=True, slots=True)
class Tipo:
    """Un tipo con lo que exige en la fecha que se consulta (None: nada cargado)."""

    id: UUID
    nombre: str
    regla: Regla | None


# --- Carga de los valores ----------------------------------------------------------------------


def leer_importe(valor: str | None, que: str) -> Decimal | None:
    if valor is None or not valor.strip():
        return None
    n = _decimal(valor.replace("$", ""), que)
    if n <= 0 or n > IMPORTE_MAXIMO:
        raise CompraInvalida(f"{que.capitalize()} tiene que ser mayor que cero.")
    if n != n.quantize(Decimal("0.01")):
        raise CompraInvalida(f"{que.capitalize()} va con hasta 2 decimales.")
    return importe(n)


def leer_porcentaje(valor: str | None, que: str) -> Decimal | None:
    if valor is None or not valor.strip():
        return None
    n = _decimal(valor.replace("%", ""), que)
    if not 0 < n <= 100 or n != n.quantize(Decimal("0.01")):
        raise CompraInvalida(f"{que.capitalize()} va de 0,01 a 100, con hasta 2 decimales.")
    return n.quantize(Decimal("0.01"))


def leer_norma(valor: str) -> str:
    norma = texto(valor)
    if len(norma) > LARGO_NORMA:
        raise CompraInvalida(f"El nombre de la norma va con hasta {LARGO_NORMA} caracteres.")
    return norma


def validar_regla(r: Regla) -> Regla:
    if r.sin_tope and r.tope is not None:
        raise CompraInvalida("Un tipo para cualquier importe no lleva tope.")
    if r.minimo_presupuestos is not None and not 1 <= r.minimo_presupuestos <= MAX_PRESUPUESTOS:
        raise CompraInvalida(f"El mínimo de presupuestos va de 1 a {MAX_PRESUPUESTOS}.")
    if r.garantia_oferta_pct is not None and not r.garantia_oferta:
        raise CompraInvalida("El porcentaje de la garantía de oferta va solo si el tipo la lleva.")
    if r.garantia_cumplimiento_pct is not None and not r.garantia_cumplimiento:
        raise CompraInvalida(
            "El porcentaje de la garantía de cumplimiento va solo si el tipo la lleva."
        )
    if not (
        r.controla_importe
        or r.minimo_presupuestos is not None
        or r.lleva_pliego
        or r.garantia_oferta
        or r.garantia_cumplimiento
    ):
        raise CompraInvalida("Cargá al menos un valor: tope, mínimo, pliego o garantías.")
    return r


def validar_dias_repetidos(dias: int | None) -> int | None:
    if dias is not None and not 1 <= dias <= MAX_DIAS_REPETIDOS:
        raise CompraInvalida(f"Los días del aviso van de 1 a {MAX_DIAS_REPETIDOS}.")
    return dias


# --- Qué tipo corresponde ----------------------------------------------------------------------


def regla_vigente(reglas: Iterable[Regla], fecha: date) -> Regla | None:
    return max(
        (r for r in reglas if r.vigente_desde <= fecha),
        key=lambda r: r.vigente_desde,
        default=None,
    )


def hay_control(tipos: Iterable[Tipo]) -> bool:
    """Con al menos un tope vigente, toda compra tiene que tener su tipo antes de adjudicar."""
    return any(t.regla is not None and t.regla.controla_importe for t in tipos)


def sugerir(tipos: Sequence[Tipo], total: Decimal | None) -> Tipo | None:
    """El tipo de menor tope donde entra el importe; si pasa todos, el que admite cualquiera."""
    if total is None:
        return None
    con_tope = sorted(
        (
            (t.regla.tope, t.nombre, t)
            for t in tipos
            if t.regla is not None and t.regla.tope is not None and total <= t.regla.tope
        ),
        key=lambda x: x[:2],
    )
    if con_tope:
        return con_tope[0][2]
    libres = sorted(
        (t for t in tipos if t.regla is not None and t.regla.sin_tope), key=lambda t: t.nombre
    )
    return libres[0] if libres else None


def pasa_el_tope(regla: Regla | None, total: Decimal | None) -> bool:
    return regla is not None and regla.tope is not None and total is not None and total > regla.tope


# --- Garantías ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Oferente:
    """Un proveedor con la base de su garantía: lo que cotizó o lo que se le adjudicó."""

    proveedor_id: UUID
    nombre: str
    base: Decimal


def importe_garantia(base: Decimal, porcentaje: Decimal | None) -> Decimal | None:
    if porcentaje is None:
        return None
    return (base * porcentaje / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)


def faltan_garantias(
    clase: ClaseGarantia,
    porcentaje: Decimal | None,
    oferentes: Iterable[Oferente],
    en_custodia: Mapping[UUID, Decimal],
) -> list[str]:
    """Qué falta de una garantía. `en_custodia`: lo recibido y no devuelto, por proveedor."""
    nombre = f"la garantía de {clase.value}"
    salida: list[str] = []
    for o in oferentes:
        tiene = en_custodia.get(o.proveedor_id)
        esperado = importe_garantia(o.base, porcentaje)
        if tiene is None:
            cuanto = f" ({formatear_pesos(esperado)})" if esperado is not None else ""
            salida.append(f"Falta {nombre} de {o.nombre}{cuanto}.")
        elif esperado is not None and tiene < esperado:
            salida.append(
                f"{nombre.capitalize()} de {o.nombre} es de {formatear_pesos(tiene)} y "
                f"corresponden {formatear_pesos(esperado)}."
            )
    return salida


def aviso_garantia_vencida(proveedor: str, clase: ClaseGarantia, vence: date) -> str:
    return f"La garantía de {clase.value} de {proveedor} venció el {formatear_fecha(vence)}."


# --- Control al adjudicar ----------------------------------------------------------------------


def observaciones(
    tipo: Tipo,
    *,
    total: Decimal | None,
    justificado: bool,
    presupuestos: int,
    pliegos: int,
    garantias: Sequence[str],
) -> list[str]:
    """Lo que no cumple la compra según su tipo. Según la regla, impide adjudicar o pide un motivo.

    `justificado`: el importe ya pasaba el tope al elegir el tipo y se escribió por qué."""
    regla = tipo.regla
    if regla is None:
        return []
    salida: list[str] = []
    if pasa_el_tope(regla, total) and not justificado:
        assert total is not None and regla.tope is not None  # lo controla pasa_el_tope
        salida.append(
            f"El total ({formatear_pesos(total)}) pasa el tope de «{tipo.nombre}» "
            f"({formatear_pesos(regla.tope)})."
        )
    if regla.minimo_presupuestos is not None and presupuestos < regla.minimo_presupuestos:
        plural = "" if regla.minimo_presupuestos == 1 else "s"
        salida.append(
            f"«{tipo.nombre}» pide al menos {regla.minimo_presupuestos} presupuesto{plural} y hay "
            f"{presupuestos}."
        )
    if regla.lleva_pliego and pliegos == 0:
        salida.append(f"«{tipo.nombre}» lleva pliego y no está cargado.")
    return salida + list(garantias)


# --- Pedidos repetidos -------------------------------------------------------------------------


def clave_articulo(descripcion: str) -> str:
    """Para comparar descripciones: sin tildes, mayúsculas ni signos."""
    plano = unicodedata.normalize("NFKD", descripcion.casefold())
    sin_tildes = "".join(c for c in plano if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in sin_tildes).split())


def articulos_en_comun(propios: Iterable[str], otros: Iterable[str]) -> list[str]:
    """Los artículos propios que también están en el otro pedido, como se escribieron."""
    claves = {clave_articulo(o) for o in otros} - {""}
    vistos: dict[str, str] = {}
    for p in propios:
        clave = clave_articulo(p)
        if clave in claves:
            vistos.setdefault(clave, p)
    return list(vistos.values())
