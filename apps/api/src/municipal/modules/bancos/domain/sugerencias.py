"""Qué conviene mirar primero para cerrar una conciliación.

Son cuentas sobre lo que quedó suelto, no una decisión: busca donde «Conciliar automáticamente» no
se anima (con más candidatos cerca) y siempre lo confirma una persona. Dos clases:

- **Grupos exactos**: un importe de un lado es la suma justa de varios del otro.
- **Casi**: falta un importe en pesos justos (los centavos coinciden), por ejemplo el banco
  $ 336.489.600,85 y el libro $ 336.459.600,85: falta un movimiento de $ 30.000,00.

Medido con enero de 2026 de una cuenta real: cambiando al azar los importes del banco, los grupos
exactos bajan de 12 a 1. Por eso se piden fechas pegadas y una sola combinación posible.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

from municipal.modules.bancos.domain.reglas import Candidato, _otra_persona

PARTES_MAXIMAS = 4
# Con más candidatos que esto se prueban hasta 3 partes: entre muchos, 4 suman casi cualquier cosa.
MUCHOS = 60
DIAS_EXACTO = 1
# «Casi» solo para importes grandes: entre los chicos siempre hay alguno parecido.
CASI_MINIMO = 1_000_000_00
CASI_PARTES = 3
CASI_UNO_A_UNO = 100  # hasta 1/100 del importe
CASI_EN_PARTES = 1000  # hasta 1/1000 si son varios


@dataclass(frozen=True, slots=True)
class Item:
    """Un renglón del banco o un movimiento del libro, con su empresa de cobro si tiene."""

    dato: Candidato
    canal: object | None = None

    @property
    def centavos(self) -> int:
        return int(self.dato.importe * 100)


@dataclass(frozen=True, slots=True)
class Hallazgo:
    renglones: list[object]
    movimientos: list[object]
    diferencia: Decimal = Decimal("0.00")  # banco − libro


def _van_juntos(banco: Item, libro: Item) -> bool:
    """El libro no nombra a otra empresa de cobro ni a otra persona que el banco."""
    return (libro.canal is None or libro.canal == banco.canal) and not _otra_persona(
        banco.dato, libro.dato
    )


type _Junta = Callable[[Item, Item], bool]


def _direcciones(
    banco: list[Item], libro: list[Item]
) -> Iterator[tuple[bool, list[Item], list[Item], _Junta]]:
    yield True, banco, libro, _van_juntos
    yield False, libro, banco, lambda total, parte: _van_juntos(parte, total)


def _posibles(total: Item, otros: list[Item], dias: int, junta: _Junta, tope: int) -> list[Item]:
    return [
        x
        for x in otros
        if (x.centavos > 0) == (total.centavos > 0)
        and abs(x.centavos) <= tope
        and abs((x.dato.fecha - total.dato.fecha).days) <= dias
        and junta(total, x)
    ]


def _unica_suma(total: int, posibles: list[Item]) -> tuple[Item, ...] | None:
    """La única combinación de 2 a `PARTES_MAXIMAS` que suma justo `total`."""
    donde: dict[int, list[int]] = defaultdict(list)
    for i, x in enumerate(posibles):
        donde[x.centavos].append(i)
    hallada: tuple[Item, ...] | None = None
    for partes in range(2, PARTES_MAXIMAS + 1):
        if len(posibles) > MUCHOS and partes == PARTES_MAXIMAS:
            break
        for c in combinations(range(len(posibles)), partes - 1):
            for j in donde.get(total - sum(posibles[i].centavos for i in c), ()):
                if j <= c[-1]:
                    continue
                if hallada is not None:
                    return None
                hallada = (*(posibles[i] for i in c), posibles[j])
    return hallada


def _sin_choques(hallados: list[Hallazgo]) -> list[Hallazgo]:
    """Si algo entra en dos, ninguno de los dos es seguro."""
    usos = Counter(i for h in hallados for i in (*h.renglones, *h.movimientos))
    return [h for h in hallados if all(usos[i] == 1 for i in (*h.renglones, *h.movimientos))]


def _libres(items: list[Item], hallados: list[Hallazgo]) -> list[Item]:
    usados = {i for h in hallados for i in (*h.renglones, *h.movimientos)}
    return [x for x in items if x.dato.id not in usados]


def _hallazgo(del_banco: bool, total: Item, partes: tuple[Item, ...]) -> Hallazgo:
    uno, varios = [total.dato.id], [x.dato.id for x in partes]
    suma = sum((x.dato.importe for x in partes), Decimal("0.00"))
    return (
        Hallazgo(uno, varios, total.dato.importe - suma)
        if del_banco
        else Hallazgo(varios, uno, suma - total.dato.importe)
    )


def grupos_exactos(banco: list[Item], libro: list[Item]) -> list[Hallazgo]:
    """Un importe de un lado contra varios del otro que suman justo eso. Primero los del mismo día
    y después los de un día de diferencia."""
    salida: list[Hallazgo] = []
    for dias in range(DIAS_EXACTO + 1):
        bs, ls = _libres(banco, salida), _libres(libro, salida)
        nuevos = []
        for del_banco, totales, otros, junta in _direcciones(bs, ls):
            for t in totales:
                posibles = _posibles(t, otros, dias, junta, abs(t.centavos) - 1)
                partes = _unica_suma(t.centavos, posibles)
                if partes:
                    nuevos.append(_hallazgo(del_banco, t, partes))
        salida += _sin_choques(nuevos)
    return salida


def casi(banco: list[Item], libro: list[Item]) -> list[Hallazgo]:
    """Importes grandes del mismo día a los que les falta algo en pesos justos."""
    nuevos: dict[tuple[frozenset[object], frozenset[object]], Hallazgo] = {}
    for del_banco, totales, otros, junta in _direcciones(banco, libro):
        for t in totales:
            total = t.centavos
            if abs(total) < CASI_MINIMO:
                continue
            margen = abs(total) // CASI_UNO_A_UNO
            posibles = _posibles(t, otros, 0, junta, abs(total) + margen)
            hallados = []
            for partes in range(1, CASI_PARTES + 1):
                if len(posibles) > MUCHOS and partes == CASI_PARTES:
                    break
                tope = margen if partes == 1 else abs(total) // CASI_EN_PARTES
                for c in combinations(posibles, partes):
                    falta = abs(total - sum(x.centavos for x in c))
                    if 0 < falta <= tope and falta % 100 == 0:
                        hallados.append(c)
            if len(hallados) == 1:
                h = _hallazgo(del_banco, t, hallados[0])
                # De a uno se encuentra igual desde los dos lados.
                nuevos[frozenset(h.renglones), frozenset(h.movimientos)] = h
    return _sin_choques(list(nuevos.values()))
