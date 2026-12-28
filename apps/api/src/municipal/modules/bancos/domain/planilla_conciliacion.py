"""Planilla de Excel en la que Tesorería ya emparejó los cobros del libro con el banco.

Se aceptan dos formas de hoja (los títulos y las columnas de más a la derecha no se miran):

- **Por depósitos**: fecha del libro, fecha del banco, importe. Una fila por depósito. Las filas de
  una misma fecha del libro forman los cobros de ese día.
- **Con comisión**: fecha del libro, importe del libro, importe del banco, fecha del banco. Una fila
  por cobro; la diferencia es la comisión que descontó la empresa.

La planilla dice qué va con qué, pero se comprueba contra lo cargado: cada fila tiene que ser un
depósito del banco (o una parte: el banco a veces acredita juntas dos filas) y los depósitos tienen
que dar el importe del cobro. Lo que no se puede comprobar queda como aviso, nunca como propuesta.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import combinations

from municipal.modules.bancos.domain.cobros_armados import CERO, margen_del_libro
from municipal.modules.bancos.domain.recaudacion import coincide_comision
from municipal.modules.bancos.domain.reglas import BancoInvalido, leer_fecha_celda
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import formatear_fecha

CENTAVO = Decimal("0.01")
# Un importe de la planilla escrito a mano puede tener un error de tipeo de centavos.
MARGEN_TIPEO = Decimal("1.00")
# Más combinaciones que esto no se prueban: la planilla tiene pocas filas por día.
MAXIMO_POR_DIA = 12
ANIOS = range(2000, 2100)


@dataclass(frozen=True, slots=True)
class Linea:
    libro: date
    banco: date
    importe: Decimal  # lo que acreditó el banco
    bruto: Decimal | None = None  # lo que carga el libro, en la hoja con comisión


@dataclass(frozen=True, slots=True)
class DelBanco:
    id: object
    fecha: date
    importe: Decimal
    canal: object
    libre: bool


@dataclass(frozen=True, slots=True)
class DelLibro:
    id: object
    fecha: date
    importe: Decimal
    canal: object
    libre: bool


@dataclass(frozen=True, slots=True)
class Corregido:
    """Un importe de la planilla que difiere en centavos del que tiene el banco."""

    fecha: date
    planilla: Decimal
    banco: Decimal


@dataclass(frozen=True, slots=True)
class Emparejado:
    cobro: object
    depositos: tuple[object, ...]  # del más viejo al más nuevo
    diferencia: Decimal  # libro − banco
    es_comision: bool = False
    corregidos: tuple[Corregido, ...] = ()


@dataclass(slots=True)
class Lectura:
    listos: list[Emparejado] = field(default_factory=list)
    ya_conciliados: int = 0
    avisos: list[str] = field(default_factory=list)


def _fecha(fila: list[str], i: int) -> date | None:
    if i >= len(fila) or not fila[i]:
        return None
    try:
        f = leer_fecha_celda(fila[i])
    except BancoInvalido:
        return None
    return f if f.year in ANIOS else None


def _importe(fila: list[str], i: int) -> Decimal | None:
    """Los números de una celda llegan con punto decimal; los escritos como texto, no se toman."""
    if i >= len(fila):
        return None
    try:
        n = Decimal(fila[i])
    except ArithmeticError:
        return None
    return n.quantize(CENTAVO) if n.is_finite() and 0 < n < 10**15 else None


def leer_lineas(hojas: list[list[list[str]]]) -> tuple[list[Linea], list[str]]:
    """Las filas que se entienden, de todas las hojas, y avisos por las que empiezan con una fecha
    pero están incompletas."""
    lineas: list[Linea] = []
    avisos: list[str] = []
    for n, hoja in enumerate(hojas, start=1):
        por_deposito: dict[int, Linea] = {}
        con_comision: dict[int, Linea] = {}
        fechadas = []
        for i, fila in enumerate(hoja, start=1):
            libro = _fecha(fila, 0)
            if libro is None:
                continue
            fechadas.append(i)
            banco, importe = _fecha(fila, 1), _importe(fila, 2)
            if banco is not None and importe is not None:
                por_deposito[i] = Linea(libro, banco, importe)
            bruto, banco = _importe(fila, 1), _fecha(fila, 3)
            if banco is not None and importe is not None and bruto is not None:
                con_comision[i] = Linea(libro, banco, importe, bruto)
        # Una fecha y un número redondo se guardan igual en Excel: decide la hoja entera.
        elegidas = con_comision if len(con_comision) >= len(por_deposito) else por_deposito
        if not elegidas:
            continue
        lineas += elegidas.values()
        avisos += [
            f"Hoja {n}, fila {i}: falta una fecha o un importe. No se tomó."
            for i in fechadas
            if i not in elegidas
        ]
    if not lineas:
        raise BancoInvalido(
            "No se reconocen los cobros en la planilla. Cada fila tiene que llevar, desde la "
            "primera columna: fecha del libro, fecha del banco e importe; o, si hay comisión "
            "descontada: fecha del libro, importe del libro, importe del banco y fecha del banco."
        )
    return lineas, avisos


def _exacta(importes: list[Decimal], total: Decimal) -> tuple[int, ...] | None:
    """La única combinación de dos o más que suma justo el total."""
    if len(importes) > MAXIMO_POR_DIA:
        return None
    halladas = [
        c
        for n in range(2, len(importes) + 1)
        for c in combinations(range(len(importes)), n)
        if sum((importes[i] for i in c), CERO) == total
    ]
    return halladas[0] if len(halladas) == 1 else None


def _depositos_de(
    filas: list[Decimal], banco: list[DelBanco]
) -> tuple[list[DelBanco], list[Corregido], list[Decimal]]:
    """Los depósitos del día que nombran esas filas, los importes corregidos y lo no hallado."""
    faltan, quedan = list(filas), list(banco)
    hallados: list[DelBanco] = []
    corregidos: list[Corregido] = []

    def tomar(d: DelBanco, indices: Iterable[int]) -> None:
        for i in sorted(indices, reverse=True):
            faltan.pop(i)
        quedan.remove(d)
        hallados.append(d)

    for d in list(quedan):
        if d.importe in faltan:
            tomar(d, [faltan.index(d.importe)])
    # El banco acreditó juntas dos o más filas de la planilla.
    for d in list(quedan):
        juntas = _exacta(faltan, d.importe)
        if juntas:
            tomar(d, juntas)
    for importe in list(faltan):
        cerca = [d for d in quedan if abs(d.importe - importe) <= MARGEN_TIPEO]
        if len(cerca) == 1:
            tomar(cerca[0], [faltan.index(importe)])
            corregidos.append(Corregido(cerca[0].fecha, importe, cerca[0].importe))
    return hallados, corregidos, faltan


def _repartir(
    depositos: list[DelBanco], cobros: list[DelLibro]
) -> tuple[list[tuple[DelLibro, tuple[DelBanco, ...]]], list[DelBanco]]:
    """Qué depósitos forman cada cobro del día, si hay una sola manera. Devuelve también los que
    sobran."""
    quedan, faltan = list(depositos), list(cobros)
    salida = []
    avanza = True
    while avanza and quedan and len(quedan) <= MAXIMO_POR_DIA:
        avanza = False
        for c in list(faltan):
            margen = margen_del_libro(c.importe)
            propios = [d for d in quedan if d.canal == c.canal]
            opciones = [
                x
                for n in range(1, len(propios) + 1)
                for x in combinations(propios, n)
                if abs(sum((d.importe for d in x), CERO) - c.importe) <= margen
            ]
            if len(opciones) != 1:
                continue
            salida.append((c, opciones[0]))
            faltan.remove(c)
            quedan = [d for d in quedan if d not in opciones[0]]
            avanza = True
    return salida, quedan


def _dia_por_depositos(
    r: Lectura, libro: date, lineas: list[Linea], banco: list[DelBanco], cobros: list[DelLibro]
) -> None:
    hallados: list[DelBanco] = []
    corregidos: list[Corregido] = []
    dia = formatear_fecha(libro)
    for fecha in sorted({x.banco for x in lineas}):
        del_dia, cambios, faltan = _depositos_de(
            [x.importe for x in lineas if x.banco == fecha], [d for d in banco if d.fecha == fecha]
        )
        hallados += del_dia
        corregidos += cambios
        r.avisos += [
            f"Cobro del {dia}: el depósito del {formatear_fecha(fecha)} por {formatear_pesos(x)} "
            "no está entre los del banco."
            for x in faltan
        ]
    del_libro = [c for c in cobros if c.fecha == libro]
    # Primero lo ya conciliado: si el cobro está cargado dos veces, no se le dan a la copia.
    hechos, usados = _repartir(
        [d for d in hallados if not d.libre], [c for c in del_libro if not c.libre]
    )
    r.ya_conciliados += len(hechos)
    listos, sobran = _repartir([d for d in hallados if d.libre], [c for c in del_libro if c.libre])
    for c, partes in listos:
        orden = sorted(partes, key=lambda d: (d.fecha, -d.importe))
        r.listos.append(
            Emparejado(
                c.id,
                tuple(d.id for d in orden),
                c.importe - sum((d.importe for d in partes), CERO),
                corregidos=tuple(
                    x
                    for x in corregidos
                    if any((d.fecha, d.importe) == (x.fecha, x.banco) for d in partes)
                ),
            )
        )
    if sobran:
        total = formatear_pesos(sum((d.importe for d in sobran), CERO))
        r.avisos.append(
            f"Cobro del {dia}: hay {len(sobran)} depósito(s) por {total} que no dan el importe de "
            "ningún cobro sin conciliar del libro de ese día."
        )
    if usados:
        r.avisos.append(
            f"Cobro del {dia}: {len(usados)} depósito(s) ya están conciliados con otro movimiento, "
            "o su período está cerrado."
        )


def _con_comision(
    r: Lectura,
    x: Linea,
    banco: list[DelBanco],
    cobros: list[DelLibro],
    porcentajes: dict[object, Decimal | None],
    tomados: set[object],
) -> None:
    assert x.bruto is not None
    nombre = f"Cobro del {formatear_fecha(x.libro)} por {formatear_pesos(x.bruto)}"
    margen = margen_del_libro(x.bruto)
    pares = [
        (c, d)
        for c in cobros
        if c.fecha == x.libro and abs(c.importe - x.bruto) <= margen and c.id not in tomados
        for d in banco
        if d.fecha == x.banco
        and d.importe == x.importe
        and d.canal == c.canal
        and d.id not in tomados
    ]
    libres = [(c, d) for c, d in pares if c.libre and d.libre]
    if not libres:
        if any(not c.libre and not d.libre for c, d in pares):
            r.ya_conciliados += 1
        else:
            motivo = (
                "el cobro o el depósito ya está conciliado con otro, o el período está cerrado"
                if pares
                else "no está ese cobro en el libro, o ese depósito en el banco"
            )
            r.avisos.append(
                f"{nombre}, con el depósito del {formatear_fecha(x.banco)} por "
                f"{formatear_pesos(x.importe)}: {motivo}."
            )
        return
    c, d = libres[0]
    comision = c.importe - d.importe
    porcentaje = porcentajes[c.canal]
    if comision <= 0 or (
        porcentaje is not None and not coincide_comision(c.importe, comision, porcentaje)
    ):
        r.avisos.append(
            f"{nombre}: la diferencia con el banco ({formatear_pesos(comision)}) no es la comisión "
            "de la empresa."
        )
        return
    tomados |= {c.id, d.id}
    r.listos.append(Emparejado(c.id, (d.id,), comision, es_comision=True))


def emparejar(
    lineas: list[Linea],
    banco: list[DelBanco],
    cobros: list[DelLibro],
    porcentajes: dict[object, Decimal | None],
) -> Lectura:
    """Lo que dice la planilla, comprobado contra lo cargado. `porcentajes`: las empresas que
    acreditan ya descontada su comisión, con el porcentaje si se conoce; las demás acreditan el
    total."""
    r = Lectura()
    enteros = [d for d in banco if d.canal not in porcentajes]
    netos = [d for d in banco if d.canal in porcentajes]
    del_total = [c for c in cobros if c.canal not in porcentajes]
    con_descuento = [c for c in cobros if c.canal in porcentajes]
    por_deposito = [x for x in lineas if x.bruto is None]
    for libro in sorted({x.libro for x in por_deposito}):
        antes = len(r.listos)
        _dia_por_depositos(
            r, libro, [x for x in por_deposito if x.libro == libro], enteros, del_total
        )
        usados = {i for e in r.listos[antes:] for i in e.depositos}
        enteros = [d for d in enteros if d.id not in usados]
    tomados: set[object] = set()
    for x in lineas:
        if x.bruto is not None:
            _con_comision(r, x, netos, con_descuento, porcentajes, tomados)
    return r
