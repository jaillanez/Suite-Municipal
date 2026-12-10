"""Resumen del circuito de un expediente: etapas, próximo paso y datos clave.

Solo lee. Los permisos los controlan los módulos consultados: el expediente tiene que ser visible
para el usuario (pasó por su oficina, o es Mesa de Entradas o un administrador).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.asistente.domain.circuito import (
    EstadoCompra,
    EstadoEtapa,
    Oficinas,
    Paso,
    ProximoPaso,
    Situacion,
    etapas,
    paso_de_compra,
    proximo_paso,
)
from municipal.modules.asistente.infrastructure.models import ConfiguracionModel
from municipal.modules.compras.application import servicio as compras
from municipal.modules.compras.domain.reglas import EstadoPedido
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application import recepcion
from municipal.modules.gasto.application import servicio as gasto
from municipal.modules.tesoreria.application import servicio as tesoreria
from municipal.shared.domain.tiempo import fecha_local, hoy_local


@dataclass(frozen=True, slots=True)
class EtapaResumen:
    clave: str
    nombre: str
    estado: EstadoEtapa


@dataclass(frozen=True, slots=True)
class DatosCompra:
    pedido_id: uuid.UUID
    pedido: str  # «n.º 12/2026»
    importe_adjudicado: Decimal | None
    preventiva: str | None
    decreto: str | None
    orden_pago: str | None


@dataclass(frozen=True, slots=True)
class Resumen:
    expediente_id: uuid.UUID
    compra: DatosCompra | None
    etapas: list[EtapaResumen]
    proximo: ProximoPaso | None
    dias_en_oficina: int
    dias_parado: int | None  # a partir de cuántos días avisar (configuración del asistente)

    @property
    def parado(self) -> bool:
        return (
            self.dias_parado is not None
            and self.proximo is not None
            and self.dias_en_oficina >= self.dias_parado
        )


async def oficinas(session: AsyncSession) -> Oficinas:
    g = await gasto.configuracion(session)
    return Oficinas(
        compras=(await compras.configuracion(session)).oficina_compras,
        contaduria=g.oficina_contaduria,
        hacienda=g.oficina_hacienda,
        auditoria=g.oficina_auditoria,
        legal=g.oficina_legal,
        intendencia=g.oficina_intendencia,
        suministro=g.oficina_suministro,
        tesoreria=(await tesoreria.configuracion(session)).oficina_tesoreria,
    )


def _numero(numero: int, anio: int) -> str:
    return f"n.º {numero}/{anio}"


async def resumen(session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID) -> Resumen:
    det = await expedientes.detalle(session, alcance, id_expediente)
    exp = det.expediente
    pedido = await compras.pedido_de_expediente(session, alcance, exp.id)

    paso: Paso | None = None
    datos: DatosCompra | None = None
    lista: list[EtapaResumen] = []
    if pedido is not None:
        estado = EstadoCompra(pedido.estado, pedido.oficina_solicitante)
        importe: Decimal | None = None
        prev = dec = orden = None
        if pedido.estado == EstadoPedido.ADJUDICADO:
            e = await gasto.estado(session, alcance, pedido.id)
            importe = e.adjudicacion.total
            if e.preventiva is not None:
                prev = _numero(e.preventiva.numero, e.preventiva.anio)
            if e.decreto is not None:
                dec = _numero(e.decreto.numero, e.decreto.anio)
            ej = await recepcion.ejecucion(session, alcance, e)
            etapa_tes: str | None = None
            if ej.etapa is not None and ej.compromiso is not None:
                c = await tesoreria.circuito(session, alcance, pedido.id)
                etapa_tes = c.etapa.value if c.etapa is not None else None
                if c.orden is not None:
                    orden = _numero(c.orden.numero, c.orden.anio)
            estado = EstadoCompra(
                pedido.estado,
                pedido.oficina_solicitante,
                gasto=e.paso.value,
                ejecucion=ej.etapa.value if ej.etapa is not None else None,
                tesoreria=etapa_tes,
            )
        paso = paso_de_compra(estado, await oficinas(session))
        lista = [EtapaResumen(c, n, s) for c, n, s in etapas(paso.etapa)]
        datos = DatosCompra(
            pedido.id, _numero(pedido.numero, pedido.anio), importe, prev, dec, orden
        )

    pendiente = det.pase_pendiente
    situacion = Situacion(
        exp.estado,
        exp.oficina_actual,
        pendiente.hacia_oficina if pendiente else None,
        len(det.actuaciones),
    )
    proximo = proximo_paso(situacion, paso, alcance.oficinas, pedido is not None)

    # Días desde que llegó a la oficina donde está: el último pase recibido, o la carátula.
    tz = get_settings().municipio_timezone
    llegada = exp.creado_en
    for p in det.pases:
        if p.recibido_en is not None and p.hacia_oficina == exp.oficina_actual:
            llegada = max(llegada, p.recibido_en)
    if pendiente is not None:
        llegada = pendiente.enviado_en
    dias = max(0, (hoy_local(tz) - fecha_local(llegada, tz)).days)
    cfg = await session.get(ConfiguracionModel, 1)
    return Resumen(exp.id, datos, lista, proximo, dias, cfg.dias_parado if cfg else None)
