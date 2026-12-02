"""Clasificadores presupuestarios: sectores, objetos del gasto y partidas.

Fuente de la estructura: el presupuesto y la ejecución oficiales 2025/2026 del municipio, tal como
están cargados en suite-tarjeta. Lo observado en esos datos:

- El código de partida tiene 11 dígitos. Se muestra como ``2-01-01-01-01-01``.
- Las partidas de gastos empiezan con 2 y las de recursos con 1.
- Los primeros 5 dígitos de una partida de gastos son su objeto del gasto (``20101`` Personal,
  ``20102`` Bienes y Servicios, etc.).
- Una partida de gastos es **directa** (de un solo sector) o **compartida** (la usan varios).

Los nombres de los niveles intermedios del código no están en la fuente: no se inventan.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum


class ClasificadorInvalido(ValueError):
    """Un dato del clasificador no cumple las reglas. El mensaje es para el usuario."""


LARGO_CODIGO_PARTIDA = 11
LARGO_PREFIJO_OBJETO = 5
LARGO_DESCRIPCION_PARTIDA = 200
LARGO_NOMBRE_OBJETO = 120
LARGO_NOMBRE_SECTOR = 160
LARGO_CODIGO_SECTOR = 10


class TipoPartida(StrEnum):
    RECURSO = "recurso"
    GASTO = "gasto"


class Asignacion(StrEnum):
    DIRECTA = "directa"
    COMPARTIDA = "compartida"


ETIQUETA_TIPO = {TipoPartida.RECURSO: "Recurso", TipoPartida.GASTO: "Gasto"}
ETIQUETA_ASIGNACION = {Asignacion.DIRECTA: "Directa", Asignacion.COMPARTIDA: "Compartida"}

_PRIMER_DIGITO = {"1": TipoPartida.RECURSO, "2": TipoPartida.GASTO}


def _texto(valor: str) -> str:
    return " ".join(valor.split())


def normalizar_codigo_partida(valor: str) -> str:
    """Acepta el código con o sin separadores (``2-01-01-01-01-01``, ``20101010101``)."""
    if re.search(r"[^\d\s.\-]", valor):
        raise ClasificadorInvalido("El código de la partida solo puede tener números.")
    codigo = re.sub(r"\D", "", valor)
    if len(codigo) != LARGO_CODIGO_PARTIDA:
        raise ClasificadorInvalido(
            f"El código de la partida debe tener {LARGO_CODIGO_PARTIDA} dígitos."
        )
    return codigo


def formatear_codigo_partida(codigo: str) -> str:
    partes = (codigo[0], codigo[1:3], codigo[3:5], codigo[5:7], codigo[7:9], codigo[9:11])
    return "-".join(partes)


def tipo_de_partida(codigo: str) -> TipoPartida:
    tipo = _PRIMER_DIGITO.get(codigo[:1])
    if tipo is None:
        raise ClasificadorInvalido(
            "El código de la partida debe empezar con 1 (recursos) o 2 (gastos)."
        )
    return tipo


def prefijo_objeto(codigo: str) -> str:
    return codigo[:LARGO_PREFIJO_OBJETO]


def normalizar_prefijo_objeto(valor: str) -> str:
    prefijo = re.sub(r"\D", "", valor)
    if len(prefijo) != LARGO_PREFIJO_OBJETO or re.search(r"[^\d\s.\-]", valor):
        raise ClasificadorInvalido(
            f"El código del objeto del gasto debe tener {LARGO_PREFIJO_OBJETO} dígitos."
        )
    if not prefijo.startswith("2"):
        raise ClasificadorInvalido("El código del objeto del gasto debe empezar con 2 (gastos).")
    return prefijo


def formatear_prefijo_objeto(prefijo: str) -> str:
    return f"{prefijo[0]}-{prefijo[1:3]}-{prefijo[3:5]}"


def validar_nombre(valor: str, que: str, largo: int, minimo: int = 3) -> str:
    limpio = _texto(valor)
    if len(limpio) < minimo:
        raise ClasificadorInvalido(f"{que} debe tener al menos {minimo} caracteres.")
    if len(limpio) > largo:
        raise ClasificadorInvalido(f"{que} no puede superar {largo} caracteres.")
    return limpio


def normalizar_codigo_sector(valor: str) -> str:
    codigo = valor.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{2,10}", codigo):
        raise ClasificadorInvalido(
            "El código del sector debe tener de 2 a 10 letras, números o guiones bajos."
        )
    return codigo


@dataclass(frozen=True, slots=True)
class DatosPartida:
    """Datos validados de una partida. El tipo y el objeto salen del código."""

    codigo: str
    descripcion: str
    tipo: TipoPartida
    objeto_prefijo: str | None
    asignacion: Asignacion | None
    sector_codigo: str | None
    activo: bool

    @classmethod
    def validar(
        cls,
        codigo: str,
        descripcion: str,
        asignacion: str | None,
        sector_codigo: str | None,
        activo: bool = True,
    ) -> DatosPartida:
        cod = normalizar_codigo_partida(codigo)
        tipo = tipo_de_partida(cod)
        desc = validar_nombre(
            descripcion, "La descripción de la partida", LARGO_DESCRIPCION_PARTIDA
        )
        sector = normalizar_codigo_sector(sector_codigo) if sector_codigo else None
        if tipo is TipoPartida.RECURSO:
            if asignacion or sector:
                raise ClasificadorInvalido(
                    "Las partidas de recursos no se asignan a sectores (directa o compartida)."
                )
            return cls(cod, desc, tipo, None, None, None, activo)
        try:
            asig = Asignacion(asignacion or "")
        except ValueError as exc:
            raise ClasificadorInvalido(
                "Indicá si la partida de gastos es directa (de un sector) o compartida."
            ) from exc
        if asig is Asignacion.COMPARTIDA and sector:
            raise ClasificadorInvalido("Una partida compartida no tiene un único sector.")
        return cls(cod, desc, tipo, prefijo_objeto(cod), asig, sector, activo)

    @property
    def sector_pendiente(self) -> bool:
        """Partida directa a la que todavía no se le asignó sector."""
        return self.asignacion is Asignacion.DIRECTA and self.sector_codigo is None
