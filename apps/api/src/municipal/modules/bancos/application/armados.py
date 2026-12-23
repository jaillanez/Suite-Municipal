"""Cobros del libro armados con varios depósitos y cobros cargados dos veces.

**Cobros armados** (ver `domain/cobros_armados.py`). Los depósitos de un cobro pueden ser de
distintos períodos, y también de antes de que empiece el libro. Al conciliarlo hay un grupo en cada
período: el del cobro lleva lo que el libro tiene de más ahí, y los otros, lo que tiene de más el
banco. Al fin de cada período cada uno muestra lo que falta del otro lado y, sumados, se compensan.

Los depósitos anteriores al libro no son renglones de ninguna conciliación: ya están en el saldo del
banco con el que arranca la primera, y el libro del sistema anterior todavía no los tenía. Por eso
descuentan del cobro sin dejar diferencia.

**Cobros repetidos**: el segundo queda en Diferencias por todo su importe, y desde ahí se hace la
contrapartida.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application.canales import activos as canales_activos
from municipal.modules.bancos.application.conciliacion import (
    _abierto,
    _base64,
    _clasificar,
    _cuit_municipio,
    _extracto,
    _movimientos_libres,
)
from municipal.modules.bancos.application.servicio import (
    CERO,
    _cuenta,
    _libro,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.cobros_armados import (
    DIAS_ATRAS,
    Cobro,
    Deposito,
    armar_cobros,
)
from municipal.modules.bancos.domain.diferencias import leer_nota
from municipal.modules.bancos.domain.especies import Especie
from municipal.modules.bancos.domain.pdf import texto_pdf
from municipal.modules.bancos.domain.recaudacion import (
    Acredita,
    Canal,
    Clase,
    RenglonBanco,
    canal_del_libro,
    clasificar,
)
from municipal.modules.bancos.domain.reglas import (
    LARGO_COMPROBANTE,
    LARGO_CONCEPTO,
    BancoInvalido,
    Sentido,
    _normalizar,
    con_signo,
    transferencia_propia,
)
from municipal.modules.bancos.domain.resumen_banco import elegir, leer_resumenes
from municipal.modules.bancos.infrastructure.models import (
    DepositoAnteriorModel,
    ExtractoModel,
    GrupoModel,
    LibroModel,
    MovimientoModel,
    RenglonModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

# Dos cobros iguales más separados que esto no se toman como el mismo cargado dos veces.
DIAS_REPETIDO = 10


@dataclass(frozen=True, slots=True)
class Parte:
    """Un depósito del cobro."""

    id: uuid.UUID
    fecha: date
    comprobante: str
    importe: Decimal
    periodo: tuple[date, date] | None  # None: anterior al comienzo del libro


@dataclass(frozen=True, slots=True)
class Propuesta:
    cobro: MovimientoModel
    canal: str
    canal_id: uuid.UUID
    partes: list[Parte]
    diferencia: Decimal  # libro − banco: centavos que perdió el archivo del libro


@dataclass(frozen=True, slots=True)
class Apartado:
    """Una conciliación de este período que no es «banco contra libro»."""

    grupo: GrupoModel
    movimientos: list[MovimientoModel]
    partes: list[Parte]
    canal: str
    deshacible: bool
    revisado: bool


@dataclass(frozen=True, slots=True)
class Repetido:
    """Un cobro sin conciliar que tiene otro igual cerca en el libro."""

    movimiento_id: uuid.UUID
    otro: MovimientoModel
    canal: bool  # es de una empresa de cobro: dos iguales es raro


@dataclass(frozen=True, slots=True)
class Armados:
    propuestas: list[Propuesta]
    apartados: list[Apartado]
    repetidos: list[Repetido]
    # Hay cobros que pueden traer depósitos de antes de que empiece el libro.
    pide_anterior: bool
    depositos_anteriores: int
    opera: bool
    antes_del_libro: Decimal | None = None  # libro − banco que ya había al empezar el libro


def _por_partes(canales: list[Canal]) -> list[Canal]:
    """Las empresas que liquidan un mismo día en partes: acreditan el total y cobran una comisión
    distinta según cómo se pagó (débito o crédito)."""
    return [
        c
        for c in canales
        if c.acredita == Acredita.BRUTO and c.frases_libro and len(c.tasas_comision) > 1
    ]


async def _abiertos(session: AsyncSession, id_cuenta: uuid.UUID) -> list[ExtractoModel]:
    return list(
        await session.scalars(
            select(ExtractoModel)
            .where(ExtractoModel.cuenta_id == id_cuenta, ExtractoModel.cerrado.is_(False))
            .order_by(ExtractoModel.desde)
        )
    )


async def _cobros_sueltos(
    session: AsyncSession, id_cuenta: uuid.UUID, lib: LibroModel
) -> list[MovimientoModel]:
    return list(
        await session.scalars(
            select(MovimientoModel)
            .where(
                MovimientoModel.cuenta_id == id_cuenta,
                MovimientoModel.anulado.is_(False),
                MovimientoModel.grupo_id.is_(None),
                MovimientoModel.sentido == Sentido.INGRESO.value,
                MovimientoModel.fecha >= lib.fecha_inicio,
            )
            # Entre dos iguales, el primero cargado es el bueno.
            .order_by(MovimientoModel.fecha, MovimientoModel.comprobante, MovimientoModel.creado_en)
        )
    )


@dataclass(slots=True)
class _Armado:
    propuesta: Propuesta
    periodo: ExtractoModel  # el del cobro
    renglones: list[RenglonModel] = field(default_factory=list)
    anteriores: list[DepositoAnteriorModel] = field(default_factory=list)


def _periodo_del_cobro(m: MovimientoModel, abiertos: list[ExtractoModel]) -> ExtractoModel | None:
    """El período abierto del cobro; si el suyo ya se cerró (quedó pendiente), el primero que
    sigue."""
    return next((e for e in abiertos if e.hasta >= m.fecha and e.desde <= m.fecha), None) or next(
        (e for e in abiertos if e.desde > m.fecha), None
    )


async def _armar(session: AsyncSession, id_cuenta: uuid.UUID, lib: LibroModel) -> list[_Armado]:
    """Todos los cobros de la cuenta que hoy se arman de una sola manera."""
    canales = await canales_activos(session)
    con_partes = _por_partes(canales)
    abiertos = await _abiertos(session, id_cuenta)
    if not con_partes or not abiertos:
        return []
    ids = {c.id for c in con_partes}
    cobros: dict[object, list[MovimientoModel]] = {}
    for m in await _cobros_sueltos(session, id_cuenta, lib):
        c = canal_del_libro(m.concepto, canales)
        if c is not None and c.id in ids and _periodo_del_cobro(m, abiertos):
            cobros.setdefault(c.id, []).append(m)
    if not cobros:
        return []
    por_id = {e.id: e for e in abiertos}
    depositos: dict[object, list[RenglonModel | DepositoAnteriorModel]] = {}
    cuit = await _cuit_municipio(session)
    por_extracto: dict[uuid.UUID, list[RenglonModel]] = {}
    for r in await session.scalars(
        select(RenglonModel)
        .where(RenglonModel.extracto_id.in_(por_id))
        .order_by(RenglonModel.fecha, RenglonModel.orden)
    ):
        por_extracto.setdefault(r.extracto_id, []).append(r)
    for renglones in por_extracto.values():
        clases = _clasificar(renglones, canales, cuit)
        for r in renglones:
            h = clases.get(r.id)
            if (
                r.grupo_id is None
                and r.importe > 0
                and h is not None
                and h.clase == Clase.RECAUDACION
                and h.canal.id in cobros
            ):
                depositos.setdefault(h.canal.id, []).append(r)
    for d in await session.scalars(
        select(DepositoAnteriorModel)
        .where(
            DepositoAnteriorModel.cuenta_id == id_cuenta, DepositoAnteriorModel.grupo_id.is_(None)
        )
        .order_by(DepositoAnteriorModel.fecha, DepositoAnteriorModel.comprobante)
    ):
        depositos.setdefault(d.canal_id, []).append(d)
    salida = []
    for c in con_partes:
        movs = {m.id: m for m in cobros.get(c.id, [])}
        deps = {d.id: d for d in depositos.get(c.id, [])}
        for a in armar_cobros(
            [Deposito(d.id, d.fecha, d.importe) for d in deps.values()],
            [Cobro(m.id, m.fecha, m.importe) for m in movs.values()],
        ):
            m = movs[a.cobro]  # type: ignore[index]
            partes = [deps[i] for i in a.depositos]  # type: ignore[index]
            periodo = _periodo_del_cobro(m, abiertos)
            assert periodo is not None and isinstance(c.id, uuid.UUID)
            armado = _Armado(
                Propuesta(m, c.nombre, c.id, [_parte(p, por_id) for p in partes], a.diferencia),
                periodo,
            )
            for p in partes:
                if isinstance(p, RenglonModel):
                    armado.renglones.append(p)
                else:
                    armado.anteriores.append(p)
            salida.append(armado)
    salida.sort(key=lambda x: (x.propuesta.cobro.fecha, x.propuesta.cobro.comprobante))
    return salida


def _parte(
    p: RenglonModel | DepositoAnteriorModel, extractos: dict[uuid.UUID, ExtractoModel]
) -> Parte:
    e = extractos[p.extracto_id] if isinstance(p, RenglonModel) else None
    return Parte(p.id, p.fecha, p.comprobante, p.importe, (e.desde, e.hasta) if e else None)


def _toca(a: _Armado, ext: ExtractoModel) -> bool:
    return a.periodo.id == ext.id or any(r.extracto_id == ext.id for r in a.renglones)


async def ver(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> Armados:
    """Lo que se puede armar en este período, lo que ya se apartó y los cobros que se repiten."""
    a = await exigir_ve(session, alcance)
    ext = await _extracto(session, id_extracto)
    lib = await _libro(session, ext.cuenta_id)
    apartados = await _apartados(session, ext, a.opera)
    anteriores = list(
        await session.scalars(
            select(DepositoAnteriorModel).where(DepositoAnteriorModel.cuenta_id == ext.cuenta_id)
        )
    )
    previo = await _antes_del_libro(session, lib, anteriores)
    if ext.cerrado:
        return Armados([], apartados, [], False, len(anteriores), False, previo)
    armados = await _armar(session, ext.cuenta_id, lib)
    canales = await canales_activos(session)
    partes = {c.id for c in _por_partes(canales)}
    listos = {x.propuesta.cobro.id for x in armados}
    cobros = await _cobros_sueltos(session, ext.cuenta_id, lib)
    primeros = lib.fecha_inicio + timedelta(days=DIAS_ATRAS)
    return Armados(
        [x.propuesta for x in armados if _toca(x, ext)],
        apartados,
        await _repetidos(session, ext, lib, cobros, canales),
        ext.desde <= primeros
        and any(
            m.fecha <= min(primeros, ext.hasta)
            and m.id not in listos
            and (c := canal_del_libro(m.concepto, canales)) is not None
            and c.id in partes
            for m in cobros
        ),
        len(anteriores),
        a.opera,
        previo,
    )


async def _antes_del_libro(
    session: AsyncSession, lib: LibroModel, anteriores: list[DepositoAnteriorModel]
) -> Decimal | None:
    """Lo que separaba al libro del banco cuando empezó el libro, sin contar los depósitos
    anteriores que ya se conciliaron. Solo si hay una conciliación que empieza ese mismo día."""
    banco = await session.scalar(
        select(ExtractoModel.saldo_inicial).where(
            ExtractoModel.cuenta_id == lib.cuenta_id, ExtractoModel.desde == lib.fecha_inicio
        )
    )
    if banco is None:
        return None
    usados = sum((d.importe for d in anteriores if d.grupo_id is not None), Decimal("0.00"))
    return lib.saldo_inicial - banco + usados


async def _apartados(session: AsyncSession, ext: ExtractoModel, opera: bool) -> list[Apartado]:
    propios = list(
        await session.scalars(
            select(GrupoModel).where(
                GrupoModel.extracto_id == ext.id, GrupoModel.especie.is_not(None)
            )
        )
    )
    if not propios:
        return []
    # De un cobro interesan todos sus grupos, también los de otros períodos.
    del_cobro: dict[uuid.UUID, uuid.UUID] = {g.id: g.id for g in propios}
    cerrados: set[uuid.UUID] = set()
    por_cobro = {g.cobro_id: g for g in propios if g.cobro_id is not None}
    if por_cobro:
        for id_g, id_cobro, cerrado in (
            await session.execute(
                select(GrupoModel.id, GrupoModel.cobro_id, ExtractoModel.cerrado)
                .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
                .where(GrupoModel.cobro_id.in_(por_cobro))
            )
        ).all():
            del_cobro[id_g] = por_cobro[id_cobro].id
            if cerrado:
                cerrados.add(por_cobro[id_cobro].id)
    movs: dict[uuid.UUID, list[MovimientoModel]] = {}
    for m in await session.scalars(
        select(MovimientoModel)
        .where(MovimientoModel.grupo_id.in_(del_cobro))
        .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
    ):
        assert m.grupo_id is not None
        movs.setdefault(del_cobro[m.grupo_id], []).append(m)
    extractos = {
        e.id: e
        for e in await session.scalars(
            select(ExtractoModel).where(ExtractoModel.cuenta_id == ext.cuenta_id)
        )
    }
    partes: dict[uuid.UUID, list[Parte]] = {}
    for modelo in (RenglonModel, DepositoAnteriorModel):
        p: RenglonModel | DepositoAnteriorModel
        for p in await session.scalars(select(modelo).where(modelo.grupo_id.in_(del_cobro))):  # type: ignore[assignment]
            assert p.grupo_id is not None
            partes.setdefault(del_cobro[p.grupo_id], []).append(_parte(p, extractos))
    nombres = {c.id: c.nombre for c in await canales_activos(session)}
    salida = [
        Apartado(
            g,
            movs.get(g.id, []),
            sorted(partes.get(g.id, []), key=lambda x: (x.fecha, x.comprobante)),
            nombres.get(g.canal_id, "") if g.canal_id else "",
            opera and not ext.cerrado and g.id not in cerrados and g.revisado_en_id is None,
            g.revisado_en_id is not None,
        )
        for g in propios
    ]
    salida.sort(key=lambda x: max((m.fecha for m in x.movimientos), default=ext.hasta))
    return salida


async def conciliar(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, cobros: list[uuid.UUID]
) -> int:
    """Concilia los cobros elegidos con los depósitos propuestos. Se vuelven a armar en el momento:
    si algo cambió, se avisa y no se toca nada."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    pedidos = set(cobros)
    if not pedidos:
        raise BancoInvalido("Elegí al menos un cobro.")
    armados = [
        x
        for x in await _armar(session, ext.cuenta_id, lib)
        if x.propuesta.cobro.id in pedidos and _toca(x, ext)
    ]
    if len(armados) != len(pedidos):
        raise BancoInvalido(
            "Algún cobro ya se concilió o cambió lo que estaba suelto: actualizá la página."
        )
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    for x in armados:
        m = x.propuesta.cobro
        id_cobro = uuid.uuid4()

        def grupo(
            id_grupo: uuid.UUID,
            periodo: uuid.UUID,
            diferencia: Decimal,
            canal: uuid.UUID = x.propuesta.canal_id,
            id_cobro: uuid.UUID = id_cobro,
        ) -> GrupoModel:
            return GrupoModel(
                id=id_grupo,
                extracto_id=periodo,
                automatico=False,
                conciliado_por=firma,
                conciliado_en=ahora,
                canal_id=canal,
                diferencia=diferencia,
                especie=Especie.COBRO.value,
                cobro_id=id_cobro,
            )

        por_periodo: dict[uuid.UUID, list[RenglonModel]] = {x.periodo.id: []}
        for r in x.renglones:
            por_periodo.setdefault(r.extracto_id, []).append(r)
        previos = sum((d.importe for d in x.anteriores), CERO)
        for id_periodo, rs in por_periodo.items():
            banco = sum((r.importe for r in rs), CERO)
            es_del_cobro = id_periodo == x.periodo.id
            g = grupo(
                id_cobro if es_del_cobro else uuid.uuid4(),
                id_periodo,
                m.importe - previos - banco if es_del_cobro else -banco,
            )
            session.add(g)
            # El del cobro va primero: los otros lo nombran.
            await session.flush()
            for r in rs:
                r.grupo_id = g.id
        m.grupo_id = id_cobro
        for d in x.anteriores:
            d.grupo_id = id_cobro
        _evento(
            session,
            alcance.actor,
            "bancos.conciliacion.cobro",
            "grupo",
            str(id_cobro),
            {
                "movimiento": str(m.id),
                "importe": str(m.importe),
                "renglones": [str(r.id) for r in x.renglones],
                "depositos_anteriores": [str(d.id) for d in x.anteriores],
                "diferencia": str(x.propuesta.diferencia),
            },
        )
    await session.commit()
    return len(armados)


async def exigir_fuera_de_un_cobro(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, id_renglon: uuid.UUID
) -> None:
    """Antes de registrar un depósito en el libro: si ya está dentro de un cobro, se duplicaría."""
    await exigir_opera(session, alcance)
    ext = await _extracto(session, id_extracto)
    for x in await _armar(session, ext.cuenta_id, await _libro(session, ext.cuenta_id)):
        if any(r.id == id_renglon for r in x.renglones):
            m = x.propuesta.cobro
            raise BancoInvalido(
                f"Este depósito ya está dentro del cobro del {formatear_fecha(m.fecha)} por "
                f"{formatear_pesos(m.importe)}: registrarlo lo duplicaría. Concilialo desde "
                "«Cobros armados»."
            )


# --- Depósitos anteriores al libro -------------------------------------------------------------


async def cargar_anteriores(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, *, pdf: str
) -> tuple[int, int]:
    """Del extracto anterior al comienzo del libro toma solo los depósitos de las empresas que
    liquidan en partes. No crea una conciliación ni cambia ningún saldo. Subirlo dos veces no
    duplica. Devuelve (nuevos, los que ya estaban)."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    datos = _base64(pdf, "No se pudo leer el PDF.")
    antes = lib.fecha_inicio - timedelta(days=1)
    resumen = elegir(
        leer_resumenes(texto_pdf(datos)),
        numero_cuenta=(await _cuenta(session, ext.cuenta_id)).numero,
        desde=lib.fecha_inicio - timedelta(days=2 * DIAS_ATRAS),
        hasta=antes,
    )
    canales = await canales_activos(session)
    cuit = await _cuit_municipio(session)
    clases = clasificar(
        [
            RenglonBanco(i, r.fecha, r.concepto, r.importe, r.comprobante)
            for i, r in enumerate(resumen.renglones)
        ],
        canales,
        lambda concepto: transferencia_propia(concepto, cuit),
    )
    ids = {c.id for c in _por_partes(canales)}
    hallados = [
        (r, h.canal.id)
        for i, r in enumerate(resumen.renglones)
        if (h := clases.get(i)) is not None
        and h.clase == Clase.RECAUDACION
        and r.importe > 0
        and h.canal.id in ids
        and r.fecha < lib.fecha_inicio
    ]
    if not hallados:
        raise BancoInvalido(
            "Ese extracto no tiene depósitos de empresas que liquidan en partes (por ejemplo, "
            "Plus Pago)."
        )
    # El primer extracto conciliado a veces repite el último día del anterior.
    existentes = {
        (d.fecha, d.comprobante, d.importe)
        for d in await session.scalars(
            select(DepositoAnteriorModel).where(DepositoAnteriorModel.cuenta_id == ext.cuenta_id)
        )
    } | {
        (r.fecha, r.comprobante, r.importe)
        for r in await session.scalars(
            select(RenglonModel)
            .join(ExtractoModel, ExtractoModel.id == RenglonModel.extracto_id)
            .where(ExtractoModel.cuenta_id == ext.cuenta_id, RenglonModel.fecha < lib.fecha_inicio)
        )
    }
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    nuevos = 0
    for r, id_canal in hallados:
        comprobante = r.comprobante[:LARGO_COMPROBANTE]
        if (r.fecha, comprobante, r.importe) in existentes:
            continue
        assert isinstance(id_canal, uuid.UUID)
        session.add(
            DepositoAnteriorModel(
                id=uuid.uuid4(),
                cuenta_id=ext.cuenta_id,
                canal_id=id_canal,
                fecha=r.fecha,
                concepto=r.concepto[:LARGO_CONCEPTO],
                comprobante=comprobante,
                importe=r.importe,
                creado_por=firma,
                creado_en=ahora,
            )
        )
        nuevos += 1
    _evento(
        session,
        alcance.actor,
        "bancos.depositos_anteriores",
        "cuenta",
        str(ext.cuenta_id),
        {"nuevos": nuevos, "desde": str(resumen.desde), "hasta": str(resumen.hasta)},
    )
    await session.commit()
    return nuevos, len(hallados) - nuevos


# --- Cobros cargados dos veces -----------------------------------------------------------------


def _concepto(m: MovimientoModel) -> str:
    return re.sub(r"\d+", "", _normalizar(m.concepto)).strip()


def _iguales(a: MovimientoModel, b: MovimientoModel) -> bool:
    return (
        a.id != b.id
        and a.sentido == b.sentido
        and a.importe == b.importe
        and abs((a.fecha - b.fecha).days) <= DIAS_REPETIDO
        and _concepto(a) == _concepto(b)
    )


async def _otro_igual(
    session: AsyncSession, movs: list[MovimientoModel]
) -> dict[uuid.UUID, MovimientoModel]:
    """Para cada cobro, el más cercano que se le parece en todo y no se marcó como repetido."""
    if not movs:
        return {}
    fechas = [m.fecha for m in movs]
    margen = timedelta(days=DIAS_REPETIDO)
    posibles: dict[Decimal, list[MovimientoModel]] = {}
    for x in await session.scalars(
        select(MovimientoModel)
        .outerjoin(GrupoModel, GrupoModel.id == MovimientoModel.grupo_id)
        .where(
            MovimientoModel.cuenta_id == movs[0].cuenta_id,
            MovimientoModel.anulado.is_(False),
            MovimientoModel.sentido == Sentido.INGRESO.value,
            MovimientoModel.importe.in_({m.importe for m in movs}),
            MovimientoModel.fecha.between(min(fechas) - margen, max(fechas) + margen),
            GrupoModel.especie.is_distinct_from(Especie.REPETIDO.value),
        )
        .order_by(MovimientoModel.fecha, MovimientoModel.comprobante)
    ):
        posibles.setdefault(x.importe, []).append(x)
    salida = {}
    for m in movs:
        iguales = [x for x in posibles.get(m.importe, []) if _iguales(m, x)]
        if iguales:
            salida[m.id] = min(iguales, key=lambda x: abs((x.fecha - m.fecha).days))
    return salida


async def _repetidos(
    session: AsyncSession,
    ext: ExtractoModel,
    lib: LibroModel,
    cobros: list[MovimientoModel],
    canales: list[Canal],
) -> list[Repetido]:
    """Se ofrece el segundo de los dos: el primero es el que tiene que quedar."""
    otros = await _otro_igual(session, [m for m in cobros if m.fecha <= ext.hasta])
    return [
        Repetido(m.id, otros[m.id], canal_del_libro(m.concepto, canales) is not None)
        for m in cobros
        if m.id in otros
        and (otros[m.id].fecha, otros[m.id].comprobante) <= (m.fecha, m.comprobante)
    ]


async def marcar_repetido(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    id_movimiento: uuid.UUID,
    nota: str,
) -> GrupoModel:
    """El cobro está dos veces en el libro: este queda en Diferencias por todo su importe, para
    hacerle la contrapartida. No cambia el libro."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    (m,) = await _movimientos_libres(session, ext, lib, [id_movimiento])
    if m.sentido != Sentido.INGRESO.value:
        raise BancoInvalido("Solo se marca así un cobro (un ingreso del libro).")
    otro = (await _otro_igual(session, [m])).get(m.id)
    if otro is None:
        raise BancoInvalido(
            f"No hay otro cobro igual en el libro a no más de {DIAS_REPETIDO} días: no parece "
            "cargado dos veces."
        )
    periodo = _periodo_del_cobro(m, await _abiertos(session, ext.cuenta_id)) or ext
    canal = canal_del_libro(m.concepto, await canales_activos(session))
    texto = leer_nota(nota) or leer_nota(
        f"Cargado dos veces: el otro es del {formatear_fecha(otro.fecha)}"
        + (f", comprobante {otro.comprobante}" if otro.comprobante else "")
    )
    grupo = GrupoModel(
        id=uuid.uuid4(),
        extracto_id=periodo.id,
        automatico=False,
        conciliado_por=_firma(alcance.actor),
        conciliado_en=ahora_utc(),
        canal_id=canal.id if canal else None,
        diferencia=con_signo(m.sentido, m.importe),
        especie=Especie.REPETIDO.value,
        nota=texto,
    )
    session.add(grupo)
    await session.flush()
    m.grupo_id = grupo.id
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.repetido",
        "grupo",
        str(grupo.id),
        {"movimiento": str(m.id), "otro": str(otro.id), "importe": str(m.importe)},
    )
    await session.commit()
    return grupo
