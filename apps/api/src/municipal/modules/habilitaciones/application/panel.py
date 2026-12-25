"""Lo que hay que atender hoy en Comercio, en números."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _hoy
from municipal.modules.habilitaciones.application import padron, rutas
from municipal.modules.habilitaciones.application.servicio import exigir_ve, fila, parametros
from municipal.modules.habilitaciones.domain.reglas import (
    ETIQUETA_SOLICITUD,
    Alerta,
    EstadoHabilitacion,
    EstadoSolicitud,
    vigente,
)
from municipal.modules.habilitaciones.infrastructure.models import (
    HabilitacionModel,
    SolicitudModel,
)


@dataclass(frozen=True, slots=True)
class Panel:
    solicitudes: list[tuple[str, str, int]]  # estado, etiqueta, cantidad
    solicitudes_abiertas: int
    inspecciones_pendientes: int
    por_vencer: int
    vencidas: int
    vigentes: int
    listas_definitiva: int
    inspecciones_mes: int
    padron: int
    a_investigar: int


ABIERTAS = (
    EstadoSolicitud.RECIBIDA,
    EstadoSolicitud.EN_REVISION,
    EstadoSolicitud.FALTA_DOCUMENTACION,
)


async def panel(session: AsyncSession, alcance: Alcance) -> Panel:
    p = parametros((await exigir_ve(session, alcance)).config)
    dia = _hoy()
    cantidades = {
        estado: cantidad
        for estado, cantidad in await session.execute(
            select(SolicitudModel.estado, func.count()).group_by(SolicitudModel.estado)
        )
    }
    # Vencida y caducada se calculan por fecha: se usa la misma regla que en la bandeja.
    filas = [fila(h, p, dia) for h in await session.scalars(select(HabilitacionModel))]
    abiertas = (EstadoHabilitacion.PROVISORIA.value, EstadoHabilitacion.CON_OBSERVACIONES.value)
    t = await padron.totales(session)
    return Panel(
        solicitudes=[
            (e.value, ETIQUETA_SOLICITUD[e], cantidades.get(e.value, 0)) for e in EstadoSolicitud
        ],
        solicitudes_abiertas=sum(cantidades.get(e.value, 0) for e in ABIERTAS),
        inspecciones_pendientes=sum(
            f.habilitacion.estado in abiertas and not f.habilitacion.inspeccion_conforme
            for f in filas
        ),
        por_vencer=sum(f.alerta is Alerta.POR_VENCER for f in filas),
        vencidas=sum(f.estado in ("VENCIDA", "CADUCADA") for f in filas),
        vigentes=sum(
            vigente(EstadoHabilitacion(h.estado), h.vence_el, dia, p)
            for h in (f.habilitacion for f in filas)
        ),
        listas_definitiva=sum(
            f.estado in abiertas and f.habilitacion.inspeccion_conforme for f in filas
        ),
        inspecciones_mes=await rutas.inspecciones_del_mes(session),
        padron=t.todos - t.posibles,
        a_investigar=t.posibles,
    )
