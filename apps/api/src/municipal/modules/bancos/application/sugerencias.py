"""«Dame sugerencias»: qué falta para cerrar una conciliación y qué conviene hacer, en orden.

Solo lee. Cada sugerencia usa las acciones que ya existen (cobros armados, automático, grupo, casi
igual, cargado dos veces), que vuelven a controlar todo y las confirma una persona.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import armados, conciliacion
from municipal.modules.bancos.application.canales import activos as canales_activos
from municipal.modules.bancos.application.conciliacion import FilaRenglon, _del_periodo, _signo
from municipal.modules.bancos.domain.recaudacion import Clase, canal_del_libro
from municipal.modules.bancos.domain.reglas import (
    Candidato,
    Resumen,
    Sentido,
    _nombra_al_mismo,
    proponer_grupos,
    proponer_pares,
)
from municipal.modules.bancos.domain.sugerencias import Hallazgo, Item, casi, grupos_exactos
from municipal.modules.bancos.infrastructure.models import (
    ExtractoModel,
    MovimientoModel,
    RenglonModel,
)
from municipal.modules.expedientes.application.servicio import Alcance

CERO = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class Grupo:
    renglones: list[RenglonModel]
    movimientos: list[MovimientoModel]
    diferencia: Decimal  # banco − libro
    mismo_nombre: bool = False  # el banco y el libro nombran a la misma persona o empresa


@dataclass(frozen=True, slots=True)
class Igual:
    """Un cobro que tiene otro igual en el libro."""

    movimiento: MovimientoModel
    otro: MovimientoModel
    en_banco: int  # cuántos depósitos de ese importe hay cerca en el banco
    marcar: bool


@dataclass(frozen=True, slots=True)
class Resto:
    """Renglones del banco que nadie explicó, del mismo tipo."""

    nombre: str
    buscar: str  # texto para filtrar la lista
    canal: bool
    entra: bool
    cantidad: int
    importe: Decimal


@dataclass(frozen=True, slots=True)
class Comienzo:
    """El libro y el banco no empezaron con el mismo saldo."""

    libro: Decimal
    banco: Decimal


@dataclass(frozen=True, slots=True)
class Sugerencias:
    extracto: ExtractoModel
    cuenta: str
    opera: bool
    resumen: Resumen
    sueltos: int
    neto_sueltos: Decimal
    listo: bool
    abiertos_antes: list[ExtractoModel]
    armados: list[armados.Propuesta]
    automatico: int
    grupos: list[Grupo]
    casi_iguales: list[Grupo]
    faltantes: list[Grupo]
    iguales: list[Igual]
    resto: list[Resto]
    comienzo: Comienzo | None


def _candidato(x: RenglonModel | MovimientoModel) -> Candidato:
    importe = x.importe if isinstance(x, RenglonModel) else _signo(x)
    return Candidato(x.id, x.fecha, importe, x.comprobante, x.concepto)


def _del_canal(f: FilaRenglon) -> object | None:
    return f.canal.canal.id if f.canal and f.canal.clase == Clase.RECAUDACION else None


def _peso(g: Grupo) -> Decimal:
    return max(
        abs(sum((r.importe for r in g.renglones), CERO)),
        abs(sum((_signo(m) for m in g.movimientos), CERO)),
    )


async def ver(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> Sugerencias:
    d = await conciliacion.detalle(session, alcance, id_extracto)
    ext = d.extracto
    a = await armados.ver(session, alcance, id_extracto)
    todos = [f for f in d.renglones if f.renglon.grupo_id is None]
    neto = sum((f.renglon.importe for f in todos), CERO)
    comienzo = await _comienzo(session, d.libro.saldo_inicial, a.antes_del_libro, ext)
    listo = (
        not ext.cerrado
        and bool(d.renglones)
        and not todos
        and d.resumen.concilia
        and not d.abiertos_antes
    )
    if ext.cerrado:
        return Sugerencias(
            ext, d.cuenta.numero, False, d.resumen, len(todos), neto, listo, [], [], 0, [], [], [],
            [], [], None,
        )  # fmt: skip

    canales = await canales_activos(session)
    por_id_r = {f.renglon.id: f.renglon for f in todos}
    propios = await _del_periodo(session, ext, d.pendientes)
    por_id_m = {m.id: m for m in propios}

    # Lo que ya resuelve un botón no se repite en los pasos siguientes.
    usados: set[object] = {p.id for x in a.propuestas for p in x.partes}
    usados |= {x.cobro.id for x in a.propuestas}

    def libres() -> tuple[list[FilaRenglon], list[MovimientoModel]]:
        return (
            [f for f in todos if f.renglon.id not in usados],
            [m for m in propios if m.id not in usados],
        )

    fs, ms = libres()
    pares = proponer_pares(
        [_candidato(f.renglon) for f in fs], [_candidato(m) for m in ms], d.tolerancia_dias
    )
    usados |= {i for par in pares for i in par}
    fs, ms = libres()
    juntos = proponer_grupos(
        [_candidato(f.renglon) for f in fs], [_candidato(m) for m in ms], d.tolerancia_dias
    )
    usados |= {i for rs, movs in juntos for i in (*rs, *movs)}
    automatico = len(pares) + sum(len(rs) for rs, _ in juntos)

    def grupo(h: Hallazgo) -> Grupo:
        usados.update(h.renglones)
        usados.update(h.movimientos)
        rs = [por_id_r[i] for i in h.renglones]  # type: ignore[index]
        movs = [por_id_m[i] for i in h.movimientos]  # type: ignore[index]
        rs.sort(key=lambda r: abs(r.importe), reverse=True)
        movs.sort(key=lambda m: m.importe, reverse=True)
        nombran = all(_nombra_al_mismo(_candidato(r), _candidato(m)) for r in rs for m in movs)
        return Grupo(rs, movs, h.diferencia, nombran)

    def items() -> tuple[list[Item], list[Item]]:
        fs, ms = libres()
        return (
            [Item(_candidato(f.renglon), _del_canal(f)) for f in fs],
            [Item(_candidato(m), _canal(m)) for m in ms],
        )

    def _canal(m: MovimientoModel) -> object | None:
        c = canal_del_libro(m.concepto, canales) if m.sentido == Sentido.INGRESO.value else None
        return c.id if c else None

    grupos = [grupo(h) for h in grupos_exactos(*items())]
    casi_iguales = [grupo(Hallazgo([r], [m], dif)) for r, m, dif in _de_a_uno(*libres())]
    explicados = set(usados)
    faltantes = [grupo(h) for h in casi(*items())]
    for lista in (grupos, casi_iguales, faltantes):
        lista.sort(key=_peso, reverse=True)
    return Sugerencias(
        ext,
        d.cuenta.numero,
        d.puede_operar,
        d.resumen,
        len(todos),
        neto,
        listo,
        d.abiertos_antes,
        a.propuestas,
        automatico,
        grupos,
        casi_iguales,
        faltantes,
        await _iguales(
            session,
            ext,
            # Si ese ya tiene sus depósitos, no está de más.
            [x for x in a.repetidos if x.movimiento_id not in {p.cobro.id for p in a.propuestas}],
            por_id_m,
            explicados,
            {m.id for g in grupos for m in g.movimientos},
        ),
        _resto(libres()[0]),
        comienzo,
    )


def _de_a_uno(
    fs: list[FilaRenglon], ms: list[MovimientoModel]
) -> list[tuple[uuid.UUID, uuid.UUID, Decimal]]:
    """Las pistas «parecido en el libro» donde los dos se eligen solo entre sí."""
    libres = {m.id for m in ms}
    elegidos: dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]] = {}
    for f in fs:
        if f.parecido is not None and f.parecido.id in libres and f.diferencia_parecido:
            elegidos.setdefault(f.parecido.id, []).append((f.renglon.id, f.diferencia_parecido))
    return [(rs[0][0], m, rs[0][1]) for m, rs in elegidos.items() if len(rs) == 1]


async def _iguales(
    session: AsyncSession,
    ext: ExtractoModel,
    repetidos: list[armados.Repetido],
    por_id: dict[uuid.UUID, MovimientoModel],
    explicados: set[object],
    agrupados: set[uuid.UUID],
) -> list[Igual]:
    """Los cobros iguales: conviene marcar el segundo si el banco no acreditó los dos. De los que no
    son de una empresa de cobro (dos vecinos pueden pagar lo mismo) solo interesa avisar que no se
    marquen los que entran en un grupo."""
    salida: list[Igual] = []
    for x in repetidos:
        m = por_id.get(x.movimiento_id)
        # Sin comprobante, cada uno señala al otro: alcanza con uno.
        if m is None or any({m.id, x.otro.id} == {y.movimiento.id, y.otro.id} for y in salida):
            continue
        en_grupo = m.id in agrupados and x.otro.id in agrupados
        if not x.canal and not en_grupo:
            continue
        margen = timedelta(days=armados.DIAS_REPETIDO)
        en_banco = (
            await session.scalar(
                select(func.count(RenglonModel.id))
                .join(ExtractoModel, ExtractoModel.id == RenglonModel.extracto_id)
                .where(
                    ExtractoModel.cuenta_id == ext.cuenta_id,
                    RenglonModel.importe == m.importe,
                    RenglonModel.fecha.between(x.otro.fecha - margen, m.fecha + margen),
                )
            )
            or 0
        )
        los_dos = m.id in explicados and x.otro.id in explicados
        salida.append(Igual(m, x.otro, en_banco, not los_dos and en_banco < 2))
    salida.sort(key=lambda x: (x.marcar, x.movimiento.importe), reverse=True)
    return salida


def _tipo(concepto: str) -> str:
    """Cómo empieza el concepto, antes del detalle: «CR TRANS INM HOME BANKING · 27…»."""
    inicio = re.split(r"\s*·|\s*\d", concepto.strip(), maxsplit=1)[0].strip()
    return inicio or concepto.strip()


def _resto(fs: list[FilaRenglon]) -> list[Resto]:
    por: dict[tuple[str, str, bool, bool], list[Decimal]] = {}
    for f in fs:
        tipo = _tipo(f.renglon.concepto)
        c = f.canal.canal if f.canal and f.canal.clase == Clase.RECAUDACION else None
        clave = (c.nombre if c else tipo, tipo, c is not None, f.renglon.importe > 0)
        por.setdefault(clave, []).append(f.renglon.importe)
    salida = [
        Resto(nombre, buscar, canal, entra, len(v), sum(v, CERO))
        for (nombre, buscar, canal, entra), v in por.items()
    ]
    salida.sort(key=lambda x: abs(x.importe), reverse=True)
    return salida


async def _comienzo(
    session: AsyncSession, saldo_libro: Decimal, antes: Decimal | None, ext: ExtractoModel
) -> Comienzo | None:
    """Solo si todavía queda algo sin explicar de antes de que empezara el libro."""
    if not antes:
        return None
    primero = await session.scalar(
        select(ExtractoModel.saldo_inicial)
        .where(ExtractoModel.cuenta_id == ext.cuenta_id)
        .order_by(ExtractoModel.desde)
        .limit(1)
    )
    return None if primero is None else Comienzo(saldo_libro, primero)
