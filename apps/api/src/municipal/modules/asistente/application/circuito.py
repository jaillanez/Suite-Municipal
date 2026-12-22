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
    Destino,
    EstadoCompra,
    EstadoEtapa,
    Oficinas,
    Paso,
    ProximoPaso,
    Situacion,
    combinar,
    etapas,
    hitos_cumplidos,
    paso_de_compra,
    proximo_paso,
)
from municipal.modules.asistente.infrastructure.models import ConfiguracionModel
from municipal.modules.compras.application import servicio as compras
from municipal.modules.compras.domain.reglas import EstadoPedido
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance, EstadoFlujo
from municipal.modules.expedientes.domain.flujos import Requisito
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


async def _estado_compra(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> tuple[EstadoCompra | None, DatosCompra | None]:
    """Estado de la compra del expediente según Compras, Gasto y Tesorería (None si no hay
    pedido)."""
    pedido = await compras.pedido_de_expediente(session, alcance, id_expediente)
    if pedido is None:
        return None, None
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
        etapas_tes: list[str] = []
        if ej.compromisos:
            c = await tesoreria.circuito(session, alcance, pedido.id)
            etapas_tes = [etapa.value for _, etapa in c.compromisos]
            if c.orden is not None:
                orden = _numero(c.orden.numero, c.orden.anio)
        falta, falta_tes = combinar(ej.etapa.value if ej.etapa is not None else None, etapas_tes)
        estado = EstadoCompra(
            pedido.estado,
            pedido.oficina_solicitante,
            gasto=e.paso.value,
            ejecucion=falta,
            tesoreria=falta_tes,
        )
    datos = DatosCompra(pedido.id, _numero(pedido.numero, pedido.anio), importe, prev, dec, orden)
    return estado, datos


async def hitos(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> frozenset[Requisito]:
    """Lo cumplido en Compras, Gasto y Tesorería, para los requisitos de los flujos."""
    estado, _ = await _estado_compra(session, alcance, id_expediente)
    return hitos_cumplidos(estado)


def _proximo_con_flujo(
    s: Situacion, ef: EstadoFlujo, paso: Paso | None, mias: frozenset[str]
) -> ProximoPaso | None:
    """Próximo paso de un expediente con tipo de trámite: lo que falta del paso actual del flujo
    o, si está todo, el pase a la oficina que sigue."""
    if s.estado != "en_oficina":
        return proximo_paso(s, None, mias, es_compra=False)
    tiene = s.oficina_actual in mias
    if ef.listo_para_pasar:
        if ef.caminos:
            return ProximoPaso(
                "Está todo lo que pide el recorrido: contestá la decisión y dale pase",
                s.oficina_actual,
                Destino.EXPEDIENTE,
                tiene,
                None,
            )
        if ef.siguiente is None:
            return ProximoPaso(
                "Se completó el recorrido: el expediente está listo para archivar",
                s.oficina_actual,
                Destino.EXPEDIENTE,
                tiene,
                None,
                "Archivar",
            )
        return ProximoPaso(
            "Está todo lo que pide el recorrido: hay que darle pase",
            s.oficina_actual,
            Destino.EXPEDIENTE,
            tiene,
            ef.siguiente,
        )
    falta = next(r for r in ef.requisitos if not r.cumplido)
    # Lo que falta lo registra un módulo (pedido, preventiva, decreto…) y le toca a esta oficina:
    # el botón lleva a la pantalla donde se hace.
    if (
        falta.clave not in ("actuacion", "adjunto", "aprobacion")
        and paso is not None
        and paso.oficina == s.oficina_actual
    ):
        return ProximoPaso(paso.texto, paso.oficina, Destino.PEDIDO, tiene, None, paso.accion)
    if falta.clave == "aprobacion" and ef.falta_aprobacion_aqui:
        accion = "Registrar la aprobación"
    elif falta.clave in ("actuacion", "adjunto"):
        accion = "Agregar la nota inicial" if s.actuaciones == 0 else "Agregar una actuación"
    else:
        accion = ""
    return ProximoPaso(falta.texto, s.oficina_actual, Destino.EXPEDIENTE, tiene, None, accion)


async def resumen(session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID) -> Resumen:
    det = await expedientes.detalle(session, alcance, id_expediente)
    exp = det.expediente
    estado, datos = await _estado_compra(session, alcance, exp.id)

    paso: Paso | None = None
    lista: list[EtapaResumen] = []
    if estado is not None:
        paso = paso_de_compra(estado, await oficinas(session))
        lista = [EtapaResumen(c, n, s) for c, n, s in etapas(paso.etapa)]

    pendiente = det.pase_pendiente
    situacion = Situacion(
        exp.estado,
        exp.oficina_actual,
        pendiente.hacia_oficina if pendiente else None,
        len(det.actuaciones),
    )
    ef = await expedientes.estado_flujo(session, alcance, exp, hitos)
    if ef is not None:
        proximo = _proximo_con_flujo(situacion, ef, paso, alcance.oficinas)
    else:
        proximo = proximo_paso(situacion, paso, alcance.oficinas, estado is not None)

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
