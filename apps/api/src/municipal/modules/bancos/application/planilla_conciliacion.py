"""Conciliar con la planilla de Excel que arma Tesorería (ver `domain/planilla_conciliacion.py`).

No agrega ni cambia movimientos del libro: solo vincula cobros y depósitos que ya están cargados. Al
confirmar se vuelve a leer la planilla, así que vale lo que hay en ese momento.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application.armados import (
    Propuesta,
    _abiertos,
    _Armado,
    _guardar_armado,
    _parte,
    _periodo_del_cobro,
)
from municipal.modules.bancos.application.canales import activos as canales_activos
from municipal.modules.bancos.application.conciliacion import (
    _abierto,
    _base64,
    _clasificar,
    _cuit_municipio,
    _extracto,
)
from municipal.modules.bancos.application.servicio import _libro, exigir_opera
from municipal.modules.bancos.domain.planilla import leer_hojas
from municipal.modules.bancos.domain.planilla_conciliacion import (
    Corregido,
    DelBanco,
    DelLibro,
    Emparejado,
    emparejar,
    leer_lineas,
)
from municipal.modules.bancos.domain.recaudacion import Acredita, Clase, canal_del_libro
from municipal.modules.bancos.domain.reglas import BancoInvalido, Sentido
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
from municipal.shared.domain.tiempo import ahora_utc


@dataclass(frozen=True, slots=True)
class Propuesto:
    propuesta: Propuesta
    es_comision: bool
    corregidos: tuple[Corregido, ...]


@dataclass(frozen=True, slots=True)
class PlanillaLeida:
    propuestos: list[Propuesto]
    ya_conciliados: int
    avisos: list[str]


@dataclass(slots=True)
class _Leida:
    listos: list[tuple[Emparejado, _Armado]]
    ya_conciliados: int
    avisos: list[str]


async def _leer(session: AsyncSession, id_cuenta: uuid.UUID, lib: LibroModel, xlsx: str) -> _Leida:
    lineas, avisos = leer_lineas(leer_hojas(_base64(xlsx, "No se pudo leer el archivo de Excel.")))
    canales = await canales_activos(session)
    por_canal = {c.id: c for c in canales}
    abiertos = await _abiertos(session, id_cuenta)
    extractos = {
        e.id: e
        for e in await session.scalars(
            select(ExtractoModel).where(ExtractoModel.cuenta_id == id_cuenta)
        )
    }
    fechas_banco = {x.banco for x in lineas}
    depositos: dict[object, RenglonModel | DepositoAnteriorModel] = {}
    banco: list[DelBanco] = []
    renglones = list(
        await session.scalars(
            select(RenglonModel)
            .where(
                RenglonModel.extracto_id.in_(extractos),
                RenglonModel.fecha.in_(fechas_banco),
                RenglonModel.importe > 0,
            )
            .order_by(RenglonModel.fecha, RenglonModel.orden)
        )
    )
    clases = _clasificar(renglones, canales, await _cuit_municipio(session))
    for r in renglones:
        h = clases.get(r.id)
        if h is None or h.clase != Clase.RECAUDACION:
            continue
        libre = r.grupo_id is None and not extractos[r.extracto_id].cerrado
        depositos[r.id] = r
        banco.append(DelBanco(r.id, r.fecha, r.importe, h.canal.id, libre))
    for d in await session.scalars(
        select(DepositoAnteriorModel)
        .where(
            DepositoAnteriorModel.cuenta_id == id_cuenta,
            DepositoAnteriorModel.fecha.in_(fechas_banco),
        )
        .order_by(DepositoAnteriorModel.fecha, DepositoAnteriorModel.comprobante)
    ):
        depositos[d.id] = d
        banco.append(DelBanco(d.id, d.fecha, d.importe, d.canal_id, d.grupo_id is None))
    movimientos: dict[object, MovimientoModel] = {}
    cobros: list[DelLibro] = []
    for m in await session.scalars(
        select(MovimientoModel)
        .where(
            MovimientoModel.cuenta_id == id_cuenta,
            MovimientoModel.anulado.is_(False),
            MovimientoModel.sentido == Sentido.INGRESO.value,
            MovimientoModel.fecha.in_({x.libro for x in lineas}),
            MovimientoModel.fecha >= lib.fecha_inicio,
        )
        # Entre dos iguales, el primero cargado es el bueno.
        .order_by(MovimientoModel.fecha, MovimientoModel.comprobante, MovimientoModel.creado_en)
    ):
        c = canal_del_libro(m.concepto, canales)
        if c is None:
            continue
        libre = m.grupo_id is None and _periodo_del_cobro(m, abiertos) is not None
        movimientos[m.id] = m
        cobros.append(DelLibro(m.id, m.fecha, m.importe, c.id, libre))
    lectura = emparejar(
        lineas,
        banco,
        cobros,
        {c.id: c.porcentaje for c in canales if c.acredita == Acredita.NETO},
    )
    listos = []
    for e in lectura.listos:
        m = movimientos[e.cobro]
        periodo = _periodo_del_cobro(m, abiertos)
        canal = canal_del_libro(m.concepto, canales)
        assert periodo is not None and canal is not None and isinstance(canal.id, uuid.UUID)
        partes = [depositos[i] for i in e.depositos]
        armado = _Armado(
            Propuesta(
                m,
                por_canal[canal.id].nombre,
                canal.id,
                [_parte(p, extractos) for p in partes],
                e.diferencia,
            ),
            periodo,
            [p for p in partes if isinstance(p, RenglonModel)],
            [p for p in partes if isinstance(p, DepositoAnteriorModel)],
        )
        if e.es_comision and (
            not armado.renglones or m.fecha > extractos[armado.renglones[0].extracto_id].hasta
        ):
            avisos.append("Un cobro tiene fecha posterior al período de su depósito: no se tomó.")
            continue
        listos.append((e, armado))
    listos.sort(key=lambda x: (x[1].propuesta.cobro.fecha, x[1].propuesta.cobro.comprobante))
    return _Leida(listos, lectura.ya_conciliados, avisos + lectura.avisos)


async def revisar(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, *, xlsx: str
) -> PlanillaLeida:
    """Qué se puede conciliar con la planilla. No guarda nada."""
    await exigir_opera(session, alcance)
    ext = await _extracto(session, id_extracto)
    x = await _leer(session, ext.cuenta_id, await _libro(session, ext.cuenta_id), xlsx)
    return PlanillaLeida(
        [Propuesto(a.propuesta, e.es_comision, e.corregidos) for e, a in x.listos],
        x.ya_conciliados,
        x.avisos,
    )


async def conciliar(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    *,
    xlsx: str,
    cobros: list[uuid.UUID],
) -> int:
    """Concilia los cobros elegidos de la planilla. Todo o nada."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    pedidos = set(cobros)
    if not pedidos:
        raise BancoInvalido("Elegí al menos un cobro.")
    leida = await _leer(session, ext.cuenta_id, lib, xlsx)
    elegidos = [(e, a) for e, a in leida.listos if e.cobro in pedidos]
    if len(elegidos) != len(pedidos):
        raise BancoInvalido(
            "Algún cobro ya se concilió o cambió lo que estaba suelto: volvé a revisar la planilla."
        )
    for e, a in elegidos:
        if e.es_comision:
            await _guardar_con_comision(session, alcance, a)
        else:
            await _guardar_armado(session, alcance, a)
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.planilla",
        "extracto",
        str(ext.id),
        {"cobros": [str(e.cobro) for e, _ in elegidos]},
    )
    await session.commit()
    return len(elegidos)


async def _guardar_con_comision(session: AsyncSession, alcance: Alcance, a: _Armado) -> None:
    """Un cobro con el depósito del que la empresa ya descontó su comisión, en el período del
    depósito (como lo hace el automático)."""
    r, p = a.renglones[0], a.propuesta
    grupo = GrupoModel(
        id=uuid.uuid4(),
        extracto_id=r.extracto_id,
        automatico=False,
        conciliado_por=_firma(alcance.actor),
        conciliado_en=ahora_utc(),
        canal_id=p.canal_id,
        diferencia=p.diferencia,
        es_comision=True,
    )
    session.add(grupo)
    await session.flush()
    r.grupo_id = p.cobro.grupo_id = grupo.id
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.con_comision",
        "extracto",
        str(r.extracto_id),
        {
            "canal": str(p.canal_id),
            "cobros": 1,
            "movimiento": str(p.cobro.id),
            "comision": str(p.diferencia),
        },
    )
