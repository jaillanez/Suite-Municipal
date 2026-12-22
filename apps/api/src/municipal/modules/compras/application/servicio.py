"""Casos de uso de compras: artículos, pedido, presupuestos y cuadro comparativo.

Quién hace qué (mismo criterio que expedientes: se actúa por la oficina que tiene el expediente):
- El pedido lo arma y lo confirma la oficina que tiene el expediente (la que pide).
- La cotización y la adjudicación las hace la oficina de Compras (configurable, COMP al
  arrancar) cuando el expediente está en ella.
- Los artículos los mantienen Compras y los administradores; la configuración, los
  administradores.
- Consultar un pedido: quien puede consultar su expediente.
Toda acción que cambia datos queda en `auditoria.evento`, en la misma transacción.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.compras.domain.contratacion import validar_dias_repetidos
from municipal.modules.compras.domain.cotizacion import (
    Condiciones,
    Origen,
    aviso_papel,
    aviso_validez,
    validar_condiciones,
)
from municipal.modules.compras.domain.informes import validar_aviso_suba
from municipal.modules.compras.domain.reglas import (
    LARGO_JUSTIFICACION,
    LARGO_LUGAR,
    LARGO_OBSERVACIONES,
    MAX_ITEMS,
    MAX_PRESUPUESTOS,
    CompraInvalida,
    Cuadro,
    EstadoPedido,
    armar_cuadro,
    datos_faltantes,
    exigir_estado,
    importe_linea,
    leer_precio,
    leer_valor_estimado,
    total_por_proveedor,
    validar_adjudicacion,
    validar_articulo,
    validar_fecha_necesaria,
    validar_item,
    validar_motivo,
    validar_obligatorios,
    validar_texto_opcional,
)
from municipal.modules.compras.infrastructure.models import (
    ArchivoPresupuestoModel,
    ArticuloModel,
    ConfiguracionModel,
    InvitacionModel,
    ItemModel,
    NumeradorModel,
    PedidoModel,
    PrecioModel,
    PresupuestoModel,
    SolicitudModel,
)
from municipal.modules.contabilidad.domain.clasificadores import formatear_codigo_partida
from municipal.modules.contabilidad.infrastructure.models import PartidaModel
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import (
    ExpedienteInvalido,
    SinPermisoExpediente,
    identificacion,
)
from municipal.modules.expedientes.infrastructure.models import ExpedienteModel, OficinaModel
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.modules.presupuesto.application import comun as presupuesto
from municipal.modules.presupuesto.domain.reglas import EstadoNecesidad
from municipal.modules.presupuesto.infrastructure.models import NecesidadModel
from municipal.modules.proveedores.domain.inscripcion import (
    Adjunto,
    DatosInvalidos,
    EstadoInscripcion,
    validar_adjunto,
)
from municipal.modules.proveedores.infrastructure.models import (
    ArchivoProveedorModel,
    DocumentoRequeridoModel,
    ProveedorModel,
    RubroModel,
)
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha, hoy_local

SIN_CONDICIONES = Condiciones()
# Largo máximo del pedido como actuación del expediente: entran siempre todos sus datos.
LARGO_ACTUACION = 8000


class NoExiste(LookupError):
    pass


class SinPermisoCompras(PermissionError):
    pass


class Repetido(ValueError):
    pass


def _firma(actor: Actor) -> str:
    return (actor.nombre or actor.id)[:120]


def _evento(
    session: AsyncSession,
    actor: Actor,
    accion: str,
    entidad: str,
    clave: str,
    datos: dict[str, Any],
) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=actor.id,
            accion=accion,
            entidad=entidad,
            entidad_id=clave[:80],
            datos={**datos, "actor_nombre": actor.nombre},
        ),
    )


def _anotar(
    session: AsyncSession, alcance: Alcance, exp: ExpedienteModel, contenido: str, fojas: int
) -> None:
    if fojas < 1:
        raise CompraInvalida("Las fojas que ocupa van de 1 a 500.")
    try:
        expedientes.anotar(session, alcance, exp, contenido, fojas)
    except ExpedienteInvalido as exc:  # fojas fuera de rango
        raise CompraInvalida(str(exc)) from exc


# --- Configuración y acceso --------------------------------------------------------------------


async def configuracion(session: AsyncSession) -> ConfiguracionModel:
    fila = await session.get(ConfiguracionModel, 1)
    if fila is None:  # la migración siembra la fila; si falta, es un error de instalación
        raise NoExiste("Falta la configuración de compras.")
    return fila


@dataclass(frozen=True, slots=True)
class AccesoCompras:
    oficina_compras: str
    es_compras: bool  # integra la oficina de Compras
    configura: bool  # administrador
    max_presupuestos: int
    datos_obligatorios: list[str]
    invitar_por_correo: bool
    dias_repetidos: int | None
    aviso_suba_pct: int | None


async def acceso(session: AsyncSession, alcance: Alcance) -> AccesoCompras:
    cfg = await configuracion(session)
    return AccesoCompras(
        oficina_compras=cfg.oficina_compras,
        es_compras=cfg.oficina_compras in alcance.oficinas,
        configura=alcance.actor.puede(Permiso.CONFIGURAR),
        max_presupuestos=cfg.max_presupuestos,
        datos_obligatorios=list(cfg.datos_obligatorios),
        invitar_por_correo=cfg.invitar_por_correo,
        dias_repetidos=cfg.dias_repetidos,
        aviso_suba_pct=cfg.aviso_suba_pct,
    )


async def actualizar_configuracion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    oficina_compras: str,
    max_presupuestos: int,
    datos_obligatorios: Sequence[str] | None = None,
    invitar_por_correo: bool | None = None,
    dias_repetidos: int | None = None,
    cambia_repetidos: bool = False,
    aviso_suba_pct: int | None = None,
    cambia_suba: bool = False,
) -> ConfiguracionModel:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise SinPermisoCompras("Solo un administrador cambia la configuración de compras.")
    of = await session.get(OficinaModel, oficina_compras)
    if of is None or not of.activa:
        raise CompraInvalida("Elegí una oficina activa para Compras.")
    if not 1 <= max_presupuestos <= MAX_PRESUPUESTOS:
        raise CompraInvalida(f"La cantidad de presupuestos va de 1 a {MAX_PRESUPUESTOS}.")
    cfg = await configuracion(session)
    obligatorios = (
        list(cfg.datos_obligatorios)
        if datos_obligatorios is None
        else validar_obligatorios(datos_obligatorios)
    )
    anterior = {
        "oficina_compras": cfg.oficina_compras,
        "max_presupuestos": cfg.max_presupuestos,
        "datos_obligatorios": list(cfg.datos_obligatorios),
        "invitar_por_correo": cfg.invitar_por_correo,
        "dias_repetidos": cfg.dias_repetidos,
        "aviso_suba_pct": cfg.aviso_suba_pct,
    }
    cfg.oficina_compras = oficina_compras
    cfg.max_presupuestos = max_presupuestos
    cfg.datos_obligatorios = obligatorios
    if invitar_por_correo is not None:
        cfg.invitar_por_correo = invitar_por_correo
    if cambia_repetidos:
        cfg.dias_repetidos = validar_dias_repetidos(dias_repetidos)
    if cambia_suba:
        cfg.aviso_suba_pct = validar_aviso_suba(aviso_suba_pct)
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "compras.configuracion",
        "configuracion",
        "1",
        {
            "antes": anterior,
            "despues": {
                "oficina_compras": oficina_compras,
                "max_presupuestos": max_presupuestos,
                "datos_obligatorios": obligatorios,
                "invitar_por_correo": cfg.invitar_por_correo,
                "dias_repetidos": cfg.dias_repetidos,
                "aviso_suba_pct": cfg.aviso_suba_pct,
            },
        },
    )
    await session.commit()
    return cfg


# --- Artículos ---------------------------------------------------------------------------------


async def _exigir_mantiene_articulos(session: AsyncSession, alcance: Alcance) -> None:
    a = await acceso(session, alcance)
    if not (a.es_compras or a.configura):
        raise SinPermisoCompras("Solo Compras y los administradores mantienen los artículos.")


async def listar_articulos(
    session: AsyncSession, *, consulta: str = "", solo_activos: bool = False, limite: int = 500
) -> list[ArticuloModel]:
    sentencia = select(ArticuloModel)
    q = " ".join(consulta.split())[:100]
    if q:
        patron = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sentencia = sentencia.where(
            or_(
                ArticuloModel.codigo.ilike(patron, escape="\\"),
                ArticuloModel.descripcion.ilike(patron, escape="\\"),
            )
        )
    if solo_activos:
        sentencia = sentencia.where(ArticuloModel.activo.is_(True))
    sentencia = sentencia.order_by(ArticuloModel.descripcion).limit(limite)
    return list((await session.execute(sentencia)).scalars())


async def crear_articulo(
    session: AsyncSession, alcance: Alcance, *, codigo: str, descripcion: str, unidad: str
) -> ArticuloModel:
    await _exigir_mantiene_articulos(session, alcance)
    a = validar_articulo(codigo, descripcion, unidad)
    existe = await session.execute(select(ArticuloModel.id).where(ArticuloModel.codigo == a.codigo))
    if existe.first() is not None:
        raise Repetido(f"Ya hay un artículo con el código {a.codigo}.")
    fila = ArticuloModel(
        id=uuid.uuid7(),
        codigo=a.codigo,
        descripcion=a.descripcion,
        unidad=a.unidad,
        activo=True,
        actualizado_en=ahora_utc(),
        actualizado_por=_firma(alcance.actor),
    )
    session.add(fila)
    _evento(
        session,
        alcance.actor,
        "compras.articulo.alta",
        "articulo",
        a.codigo,
        {"descripcion": a.descripcion, "unidad": a.unidad},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(f"Ya hay un artículo con el código {a.codigo}.") from exc
    return fila


async def actualizar_articulo(
    session: AsyncSession,
    alcance: Alcance,
    id_articulo: uuid.UUID,
    *,
    descripcion: str,
    unidad: str,
    activo: bool,
) -> ArticuloModel:
    await _exigir_mantiene_articulos(session, alcance)
    fila = await session.get(ArticuloModel, id_articulo, with_for_update=True)
    if fila is None:
        raise NoExiste("El artículo no existe.")
    a = validar_articulo(fila.codigo, descripcion, unidad)
    anterior = {"descripcion": fila.descripcion, "unidad": fila.unidad, "activo": fila.activo}
    fila.descripcion, fila.unidad, fila.activo = a.descripcion, a.unidad, activo
    fila.actualizado_en = ahora_utc()
    fila.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "compras.articulo.cambio",
        "articulo",
        fila.codigo,
        {
            "antes": anterior,
            "despues": {"descripcion": a.descripcion, "unidad": a.unidad, "activo": activo},
        },
    )
    await session.commit()
    return fila


# --- Proveedores que pueden cotizar --------------------------------------------------------------


async def proveedores_inscriptos(
    session: AsyncSession, alcance: Alcance, *, consulta: str = ""
) -> list[ProveedorModel]:
    a = await acceso(session, alcance)
    if not a.es_compras:
        raise SinPermisoCompras("Solo Compras carga presupuestos.")
    sentencia = select(ProveedorModel).where(
        ProveedorModel.estado == EstadoInscripcion.INSCRIPTO.value
    )
    q = " ".join(consulta.split())[:100]
    if q:
        patron = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sentencia = sentencia.where(
            or_(
                ProveedorModel.razon_social.ilike(patron, escape="\\"),
                ProveedorModel.nombre_fantasia.ilike(patron, escape="\\"),
                ProveedorModel.cuit.like(patron, escape="\\"),
            )
        )
    sentencia = sentencia.order_by(ProveedorModel.razon_social).limit(200)
    return list((await session.execute(sentencia)).scalars())


# --- Pedido ------------------------------------------------------------------------------------


async def _pedido(
    session: AsyncSession, id_pedido: uuid.UUID, para_actualizar: bool = False
) -> PedidoModel:
    fila = await session.get(
        PedidoModel, id_pedido, with_for_update=para_actualizar, populate_existing=True
    )
    if fila is None:
        raise NoExiste("El pedido no existe.")
    return fila


async def _visible(session: AsyncSession, alcance: Alcance, pedido: PedidoModel) -> None:
    try:
        await expedientes.exigir_visible(session, alcance, pedido.expediente_id)
    except expedientes.NoExiste as exc:
        raise NoExiste("El pedido no existe o su expediente no pasó por tu oficina.") from exc
    except SinPermisoExpediente as exc:
        raise SinPermisoCompras(str(exc)) from exc


async def _tomar_expediente(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> ExpedienteModel:
    """Bloquea el expediente y exige que esté en una oficina del usuario."""
    try:
        return await expedientes.tomar_en_oficina(session, alcance, id_expediente)
    except expedientes.NoExiste as exc:
        raise NoExiste(str(exc)) from exc
    except SinPermisoExpediente as exc:
        raise SinPermisoCompras(
            "Solo la oficina que tiene el expediente puede hacer esto."
        ) from exc
    except ExpedienteInvalido as exc:
        raise CompraInvalida(str(exc)) from exc


async def _tomar_para_compras(
    session: AsyncSession, alcance: Alcance, pedido: PedidoModel
) -> ExpedienteModel:
    cfg = await configuracion(session)
    exp = await _tomar_expediente(session, alcance, pedido.expediente_id)
    if exp.oficina_actual != cfg.oficina_compras:
        raise SinPermisoCompras(
            "La cotización la hace Compras cuando el expediente está en su oficina."
        )
    return exp


async def _tomar_para_solicitante(
    session: AsyncSession, alcance: Alcance, pedido: PedidoModel
) -> ExpedienteModel:
    exp = await _tomar_expediente(session, alcance, pedido.expediente_id)
    if exp.oficina_actual != pedido.oficina_solicitante:
        raise SinPermisoCompras(
            "El pedido lo modifica la oficina que lo pidió, mientras tiene el expediente."
        )
    return exp


async def _siguiente_numero(session: AsyncSession, anio: int) -> int:
    # Crea el contador del año si falta (sin chocar con otro pedido simultáneo) y lo bloquea.
    await session.execute(
        insert(NumeradorModel).values(anio=anio, ultimo=0).on_conflict_do_nothing()
    )
    fila = await session.get(NumeradorModel, anio, with_for_update=True, populate_existing=True)
    assert fila is not None
    fila.ultimo += 1
    return fila.ultimo


@dataclass(frozen=True, slots=True)
class DatosPedido:
    """Lo que completa la oficina que pide, como llega del formulario."""

    oficina_destino: str
    observaciones: str = ""
    justificacion: str = ""
    lugar_entrega: str = ""
    valor_estimado: str = ""
    fecha_necesaria: date | None = None
    rubro_id: uuid.UUID | None = None
    partida_codigo: str | None = None
    necesidad_id: uuid.UUID | None = None


async def necesidades_disponibles(
    session: AsyncSession, actor: Actor, anio: int
) -> list[NecesidadModel]:
    """Necesidades aprobadas del año que la persona puede ver en Presupuesto (Hacienda, todas;
    un responsable, las de su sector)."""
    alcance = await presupuesto.alcance_de(session, actor)
    if not alcance.participa:
        return []
    consulta = select(NecesidadModel).where(
        NecesidadModel.anio == anio, NecesidadModel.estado == EstadoNecesidad.APROBADA.value
    )
    if not alcance.hacienda:
        consulta = consulta.where(NecesidadModel.sector_codigo.in_(alcance.sectores))
    consulta = consulta.order_by(NecesidadModel.descripcion).limit(500)
    return list((await session.execute(consulta)).scalars())


async def _aplicar_datos(
    session: AsyncSession, alcance: Alcance, pedido: PedidoModel, d: DatosPedido
) -> None:
    """Valida y copia los datos al pedido. Un rubro, partida o necesidad que ya tenía se conserva
    aunque después se haya dado de baja."""
    destino = await session.get(OficinaModel, d.oficina_destino)
    if destino is None or not destino.activa:
        raise CompraInvalida("Elegí la oficina de destino de lo que se compra.")
    estimado = leer_valor_estimado(d.valor_estimado)
    partida = d.partida_codigo or None
    if d.necesidad_id is not None and d.necesidad_id != pedido.necesidad_id:
        disponibles = {
            n.id: n for n in await necesidades_disponibles(session, alcance.actor, pedido.anio)
        }
        nec = disponibles.get(d.necesidad_id)
        if nec is None:
            raise CompraInvalida("Elegí una necesidad aprobada de tu sector para este año.")
        # Lo que la oficina no cargó sale de la necesidad aprobada.
        partida = partida or nec.partida_codigo
        if estimado is None and nec.costo_total > 0:
            estimado = nec.costo_total
    if d.rubro_id is not None and d.rubro_id != pedido.rubro_id:
        rubro = await session.get(RubroModel, d.rubro_id)
        if rubro is None or not rubro.activo:
            raise CompraInvalida("Elegí un rubro de la lista.")
    if partida is not None and partida != pedido.partida_codigo:
        fila = await session.get(PartidaModel, partida)
        if fila is None or fila.tipo != "gasto" or not fila.activo:
            raise CompraInvalida("Elegí una partida de gasto de la lista.")
    pedido.oficina_destino = destino.codigo
    pedido.observaciones = validar_texto_opcional(
        d.observaciones, "las observaciones", LARGO_OBSERVACIONES
    )
    pedido.justificacion = validar_texto_opcional(
        d.justificacion, "la justificación", LARGO_JUSTIFICACION
    )
    pedido.lugar_entrega = validar_texto_opcional(
        d.lugar_entrega, "el lugar de entrega", LARGO_LUGAR
    )
    pedido.fecha_necesaria = validar_fecha_necesaria(d.fecha_necesaria, pedido.fecha)
    pedido.valor_estimado = estimado
    pedido.rubro_id = d.rubro_id
    pedido.partida_codigo = partida
    pedido.necesidad_id = d.necesidad_id


async def crear_pedido(
    session: AsyncSession,
    alcance: Alcance,
    *,
    id_expediente: uuid.UUID,
    datos: DatosPedido,
) -> PedidoModel:
    exp = await _tomar_expediente(session, alcance, id_expediente)
    ya = await session.execute(select(PedidoModel.id).where(PedidoModel.expediente_id == exp.id))
    if ya.first() is not None:
        raise Repetido("Este expediente ya tiene su pedido.")
    tz = get_settings().municipio_timezone
    hoy = hoy_local(tz)
    momento = ahora_utc()
    fila = PedidoModel(
        id=uuid.uuid7(),
        anio=hoy.year,
        expediente_id=exp.id,
        oficina_solicitante=exp.oficina_actual,
        fecha=hoy,
        estado=EstadoPedido.BORRADOR,
        creado_en=momento,
        creado_por=_firma(alcance.actor),
        confirmado_en=None,
        confirmado_por=None,
        adjudicado_en=None,
        adjudicado_por=None,
        actualizado_en=momento,
    )
    await _aplicar_datos(session, alcance, fila, datos)
    fila.numero = await _siguiente_numero(session, hoy.year)
    session.add(fila)
    _evento(
        session,
        alcance.actor,
        "compras.pedido.alta",
        "pedido",
        str(fila.id),
        {
            "numero": f"{fila.numero}/{fila.anio}",
            "expediente": identificacion(exp.numero, exp.letra, exp.anio),
            "oficina": exp.oficina_actual,
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Este expediente ya tiene su pedido.") from exc
    return fila


async def actualizar_pedido(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    datos: DatosPedido,
) -> PedidoModel:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_solicitante(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.BORRADOR, accion="cambiar el pedido")
    await _aplicar_datos(session, alcance, pedido, datos)
    pedido.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "compras.pedido.cambio",
        "pedido",
        str(pedido.id),
        {
            "destino": pedido.oficina_destino,
            "valor_estimado": str(pedido.valor_estimado) if pedido.valor_estimado else None,
            "partida": pedido.partida_codigo,
            "necesidad": str(pedido.necesidad_id) if pedido.necesidad_id else None,
        },
    )
    await session.commit()
    return pedido


async def _items(session: AsyncSession, id_pedido: uuid.UUID) -> list[ItemModel]:
    return list(
        (
            await session.execute(
                select(ItemModel).where(ItemModel.pedido_id == id_pedido).order_by(ItemModel.orden)
            )
        ).scalars()
    )


async def agregar_item(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    descripcion: str,
    cantidad: str,
    unidad: str,
) -> ItemModel:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_solicitante(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.BORRADOR, accion="agregar artículos")
    it = validar_item(descripcion, cantidad, unidad)
    items = await _items(session, pedido.id)
    if len(items) >= MAX_ITEMS:
        raise CompraInvalida(f"Un pedido tiene hasta {MAX_ITEMS} artículos.")
    fila = ItemModel(
        id=uuid.uuid7(),
        pedido_id=pedido.id,
        orden=max((i.orden for i in items), default=0) + 1,
        descripcion=it.descripcion,
        cantidad=it.cantidad,
        unidad=it.unidad,
        articulo_id=None,
        presupuesto_adjudicado_id=None,
        motivo_adjudicacion="",
    )
    session.add(fila)
    pedido.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "compras.pedido.item",
        "pedido",
        str(pedido.id),
        {"descripcion": it.descripcion, "cantidad": str(it.cantidad), "unidad": it.unidad},
    )
    await session.commit()
    return fila


async def _item(session: AsyncSession, pedido: PedidoModel, id_item: uuid.UUID) -> ItemModel:
    fila = await session.get(ItemModel, id_item)
    if fila is None or fila.pedido_id != pedido.id:
        raise NoExiste("El artículo no está en este pedido.")
    return fila


async def actualizar_item(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_item: uuid.UUID,
    *,
    descripcion: str,
    cantidad: str,
    unidad: str,
) -> ItemModel:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_solicitante(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.BORRADOR, accion="cambiar artículos")
    fila = await _item(session, pedido, id_item)
    it = validar_item(descripcion, cantidad, unidad)
    fila.descripcion, fila.cantidad, fila.unidad = it.descripcion, it.cantidad, it.unidad
    pedido.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "compras.pedido.item",
        "pedido",
        str(pedido.id),
        {"item": fila.orden, "descripcion": it.descripcion, "cantidad": str(it.cantidad)},
    )
    await session.commit()
    return fila


async def quitar_item(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_item: uuid.UUID
) -> None:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_solicitante(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.BORRADOR, accion="quitar artículos")
    fila = await _item(session, pedido, id_item)
    await session.delete(fila)
    pedido.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "compras.pedido.item_quitado",
        "pedido",
        str(pedido.id),
        {"item": fila.orden, "descripcion": fila.descripcion},
    )
    await session.commit()


def _cantidad_legible(c: Decimal) -> str:
    texto = f"{c.normalize():f}"
    entero, _, dec = texto.partition(".")
    con_miles = f"{int(entero):,}".replace(",", ".")
    return f"{con_miles},{dec}" if dec else con_miles


async def faltan_datos(session: AsyncSession, pedido: PedidoModel) -> list[str]:
    """Datos obligatorios (según la configuración) que faltan para confirmar."""
    cfg = await configuracion(session)
    return datos_faltantes(
        cfg.datos_obligatorios,
        {
            "justificacion": pedido.justificacion,
            "rubro": pedido.rubro_id,
            "valor_estimado": pedido.valor_estimado,
            "fecha_necesaria": pedido.fecha_necesaria,
            "lugar_entrega": pedido.lugar_entrega,
            "partida": pedido.partida_codigo,
        },
    )


async def _texto_pedido(
    session: AsyncSession, pedido: PedidoModel, items: Sequence[ItemModel]
) -> str:
    """El pedido como queda en el expediente. Si es muy largo se recortan los renglones, nunca
    los datos."""
    datos: list[str] = []
    if pedido.justificacion:
        datos.append(f"Para qué se necesita: {pedido.justificacion}")
    if pedido.rubro_id is not None:
        rubro = await session.get(RubroModel, pedido.rubro_id)
        if rubro is not None:
            datos.append(f"Rubro: {rubro.nombre}")
    if pedido.valor_estimado is not None:
        datos.append(f"Valor estimado: {formatear_pesos(pedido.valor_estimado)}")
    if pedido.fecha_necesaria is not None:
        datos.append(f"Se necesita para el {formatear_fecha(pedido.fecha_necesaria)}")
    if pedido.lugar_entrega:
        datos.append(f"Lugar de entrega: {pedido.lugar_entrega}")
    if pedido.partida_codigo is not None:
        partida = await session.get(PartidaModel, pedido.partida_codigo)
        if partida is not None:
            datos.append(
                f"Partida sugerida: {formatear_codigo_partida(partida.codigo)} "
                f"{partida.descripcion}"
            )
    if pedido.necesidad_id is not None:
        nec = await session.get(NecesidadModel, pedido.necesidad_id)
        if nec is not None:
            datos.append(
                f"Necesidad aprobada en el presupuesto {nec.anio}: {nec.descripcion[:300]}"
            )
    if pedido.observaciones:
        datos.append(f"Observaciones: {pedido.observaciones}")
    pie = "\n\n" + "\n".join(datos) if datos else ""
    cabeza = f"Pedido n.º {pedido.numero}/{pedido.anio}. Se solicita:"
    lugar = LARGO_ACTUACION - len(cabeza) - len(pie) - 80
    renglones = ""
    for n, i in enumerate(items):
        linea = f"\n{i.orden}. {i.descripcion}: {_cantidad_legible(i.cantidad)} {i.unidad}"
        if len(renglones) + len(linea) > lugar:
            renglones += f"\n(y {len(items) - n} renglones más, en el pedido)"
            break
        renglones += linea
    return cabeza + renglones + pie


async def confirmar_pedido(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, *, fojas: int
) -> PedidoModel:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    exp = await _tomar_para_solicitante(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.BORRADOR, accion="confirmar el pedido")
    items = await _items(session, pedido.id)
    if not items:
        raise CompraInvalida("Agregá al menos un artículo antes de confirmar el pedido.")
    faltan = await faltan_datos(session, pedido)
    if faltan:
        raise CompraInvalida(
            f"Antes de confirmar, completá en «Editar datos»: {', '.join(faltan)}."
        )
    _anotar(session, alcance, exp, await _texto_pedido(session, pedido, items), fojas)
    momento = ahora_utc()
    pedido.estado = EstadoPedido.CONFIRMADO
    pedido.confirmado_en = momento
    pedido.confirmado_por = _firma(alcance.actor)
    pedido.actualizado_en = momento
    _evento(
        session,
        alcance.actor,
        "compras.pedido.confirmado",
        "pedido",
        str(pedido.id),
        {"numero": f"{pedido.numero}/{pedido.anio}", "items": len(items)},
    )
    await session.commit()
    return pedido


async def asignar_articulo(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_item: uuid.UUID,
    *,
    id_articulo: uuid.UUID | None,
) -> ItemModel:
    """Compras vincula el renglón del pedido con un artículo del catálogo (código)."""
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="cambiar el artículo")
    fila = await _item(session, pedido, id_item)
    if id_articulo is not None:
        art = await session.get(ArticuloModel, id_articulo)
        if art is None or not art.activo:
            raise CompraInvalida("Elegí un artículo activo del catálogo.")
    fila.articulo_id = id_articulo
    pedido.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "compras.pedido.articulo",
        "pedido",
        str(pedido.id),
        {"item": fila.orden, "articulo": str(id_articulo) if id_articulo else None},
    )
    await session.commit()
    return fila


# --- Presupuestos ------------------------------------------------------------------------------


async def recepcion_abierta_hasta(session: AsyncSession, id_pedido: uuid.UUID) -> datetime | None:
    """Hasta cuándo se reciben presupuestos, si el plazo todavía corre."""
    cierre = await session.scalar(
        select(SolicitudModel.cierre_en).where(SolicitudModel.pedido_id == id_pedido)
    )
    return cierre if cierre is not None and cierre > ahora_utc() else None


async def _presupuestos(
    session: AsyncSession, id_pedido: uuid.UUID, *, con_cerrados: bool = False
) -> list[PresupuestoModel]:
    """Los presupuestos que se pueden ver. Lo que cargó un proveedor con su enlace queda cerrado
    hasta que vence el plazo: `con_cerrados` es solo para controlar columnas y repetidos, nunca
    para mostrar."""
    consulta = select(PresupuestoModel).where(PresupuestoModel.pedido_id == id_pedido)
    if not con_cerrados and await recepcion_abierta_hasta(session, id_pedido) is not None:
        consulta = consulta.where(PresupuestoModel.origen != Origen.PROVEEDOR.value)
    consulta = consulta.order_by(PresupuestoModel.columna)
    return list((await session.execute(consulta)).scalars())


async def _precios(
    session: AsyncSession, ids_presupuestos: Sequence[uuid.UUID]
) -> dict[tuple[uuid.UUID, uuid.UUID], Decimal]:
    if not ids_presupuestos:
        return {}
    filas = await session.execute(
        select(PrecioModel).where(PrecioModel.presupuesto_id.in_(list(ids_presupuestos)))
    )
    return {(p.presupuesto_id, p.item_id): p.precio_unitario for p in filas.scalars()}


def _leer_precios(
    items: Sequence[ItemModel], precios: dict[uuid.UUID, str]
) -> dict[uuid.UUID, Decimal]:
    ids = {i.id for i in items}
    leidos: dict[uuid.UUID, Decimal] = {}
    for item_id, valor in precios.items():
        if item_id not in ids:
            raise CompraInvalida("Hay un precio para un artículo que no está en el pedido.")
        if str(valor).strip() == "":
            continue  # ese proveedor no cotizó el artículo
        leidos[item_id] = leer_precio(valor)
    if not leidos:
        raise CompraInvalida("Cargá el precio de al menos un artículo.")
    return leidos


@dataclass(frozen=True, slots=True)
class ArchivoRecibido:
    nombre: str
    contenido: bytes


def _leer_archivo(
    archivo: ArchivoRecibido | None, que: str = "Presupuesto original"
) -> Adjunto | None:
    if archivo is None:
        return None
    cfg = get_settings()
    try:
        return validar_adjunto(
            documento_id="presupuesto",
            nombre_documento=que,
            exige_vencimiento=False,
            nombre_archivo=archivo.nombre,
            contenido=archivo.contenido,
            vencimiento=None,
            hoy=hoy_local(cfg.municipio_timezone),
            tamano_maximo=cfg.proveedores_archivo_max_mb * 1024 * 1024,
        )
    except DatosInvalidos as exc:
        raise CompraInvalida(str(exc)) from exc


async def guardar_archivo(
    session: AsyncSession, id_presupuesto: uuid.UUID, archivo: Adjunto | None
) -> None:
    """Guarda (o reemplaza) el presupuesto original. None: no cambia el que haya."""
    if archivo is None:
        return
    fila = await session.get(ArchivoPresupuestoModel, id_presupuesto)
    if fila is None:
        fila = ArchivoPresupuestoModel(presupuesto_id=id_presupuesto)
        session.add(fila)
    fila.nombre, fila.tipo = archivo.nombre_archivo, archivo.tipo
    fila.tamano, fila.contenido = len(archivo.contenido), archivo.contenido
    fila.sha256 = hashlib.sha256(archivo.contenido).hexdigest()
    fila.subido_en = ahora_utc()


async def quitar_archivo(
    session: AsyncSession, id_presupuesto: uuid.UUID
) -> ArchivoPresupuestoModel | None:
    fila = await session.get(ArchivoPresupuestoModel, id_presupuesto)
    if fila is not None:
        await session.delete(fila)
        await session.flush()
    return fila


async def guardar_precios(
    session: AsyncSession, id_presupuesto: uuid.UUID, leidos: dict[uuid.UUID, Decimal]
) -> dict[uuid.UUID, Decimal]:
    """Deja en el presupuesto exactamente estos precios. Devuelve los que había."""
    filas = (
        await session.execute(
            select(PrecioModel).where(PrecioModel.presupuesto_id == id_presupuesto)
        )
    ).scalars()
    existentes = {f.item_id: f for f in filas}
    anteriores = {k: f.precio_unitario for k, f in existentes.items()}
    for item_id, fila in existentes.items():
        if item_id not in leidos:
            await session.delete(fila)
    for item_id, precio in leidos.items():
        if item_id in existentes:
            existentes[item_id].precio_unitario = precio
        else:
            session.add(
                PrecioModel(presupuesto_id=id_presupuesto, item_id=item_id, precio_unitario=precio)
            )
    return anteriores


async def nuevo_presupuesto(
    session: AsyncSession,
    pedido: PedidoModel,
    prov: ProveedorModel,
    *,
    fecha: date,
    condiciones: Condiciones,
    origen: Origen,
    cargado_por: str,
) -> PresupuestoModel:
    """Agrega la columna al cuadro. Quien llama ya bloqueó el pedido y controló los permisos."""
    existentes = await _presupuestos(session, pedido.id, con_cerrados=True)
    repetido = next((p for p in existentes if p.proveedor_id == prov.id), None)
    if repetido is not None:
        if (
            repetido.origen == Origen.PROVEEDOR
            and await recepcion_abierta_hasta(session, pedido.id) is not None
        ):
            raise Repetido(
                "Ese proveedor ya mandó su presupuesto con el enlace: se ve cuando venza el plazo."
            )
        raise Repetido("Ese proveedor ya tiene un presupuesto en este pedido: corregilo.")
    cfg = await configuracion(session)
    # A los invitados que todavía pueden contestar se les guarda el lugar.
    reservados = 0
    if await recepcion_abierta_hasta(session, pedido.id) is not None:
        con_presupuesto = {p.proveedor_id for p in existentes} | {prov.id}
        invitados = await session.execute(
            select(InvitacionModel.proveedor_id).where(
                InvitacionModel.pedido_id == pedido.id, InvitacionModel.no_cotiza_en.is_(None)
            )
        )
        reservados = len(set(invitados.scalars()) - con_presupuesto)
    if len(existentes) + reservados >= cfg.max_presupuestos:
        detalle_reserva = (
            f" y hay {reservados} invitado(s) que todavía pueden contestar" if reservados else ""
        )
        raise CompraInvalida(
            f"El cuadro comparativo admite hasta {cfg.max_presupuestos} presupuestos"
            f"{detalle_reserva}."
        )
    ocupadas = {p.columna for p in existentes}
    fila = PresupuestoModel(
        id=uuid.uuid7(),
        pedido_id=pedido.id,
        columna=next(c for c in range(1, MAX_PRESUPUESTOS + 1) if c not in ocupadas),
        proveedor_id=prov.id,
        proveedor_cuit=prov.cuit,
        proveedor_nombre=prov.razon_social[:200],
        fecha=fecha,
        origen=origen.value,
        cargado_en=ahora_utc(),
        cargado_por=cargado_por,
    )
    _poner_condiciones(fila, condiciones)
    session.add(fila)
    await session.flush()
    return fila


def _poner_condiciones(fila: PresupuestoModel, c: Condiciones) -> None:
    fila.valido_hasta, fila.plazo_entrega, fila.forma_pago = (
        c.valido_hasta,
        c.plazo_entrega,
        c.forma_pago,
    )


def _validar_fecha_presupuesto(fecha: date) -> None:
    if fecha > hoy_local(get_settings().municipio_timezone):
        raise CompraInvalida("La fecha del presupuesto no puede ser posterior a hoy.")


async def cargar_presupuesto(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_proveedor: uuid.UUID,
    fecha: date,
    precios: dict[uuid.UUID, str],
    condiciones: Condiciones = SIN_CONDICIONES,
    archivo: ArchivoRecibido | None = None,
) -> PresupuestoModel:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="cargar presupuestos")
    prov = await session.get(ProveedorModel, id_proveedor)
    if prov is None or prov.estado != EstadoInscripcion.INSCRIPTO.value:
        raise CompraInvalida(
            "Solo pueden cotizar proveedores inscriptos en el registro de proveedores."
        )
    _validar_fecha_presupuesto(fecha)
    adjunto = _leer_archivo(archivo)
    leidos = _leer_precios(await _items(session, pedido.id), precios)
    fila = await nuevo_presupuesto(
        session,
        pedido,
        prov,
        fecha=fecha,
        condiciones=validar_condiciones(condiciones, fecha),
        origen=Origen.COMPRAS,
        cargado_por=_firma(alcance.actor),
    )
    await guardar_precios(session, fila.id, leidos)
    await guardar_archivo(session, fila.id, adjunto)
    # Si había avisado que no cotizaba y al final cotizó, vale el presupuesto.
    invitacion = await session.scalar(
        select(InvitacionModel).where(
            InvitacionModel.pedido_id == pedido.id, InvitacionModel.proveedor_id == prov.id
        )
    )
    if invitacion is not None:
        invitacion.no_cotiza_en, invitacion.no_cotiza_motivo = None, ""
    pedido.actualizado_en = ahora_utc()
    # El CUIT no va a la auditoría ni a los logs (regla del proyecto); alcanza con el id.
    _evento(
        session,
        alcance.actor,
        "compras.presupuesto.alta",
        "pedido",
        str(pedido.id),
        {
            "columna": fila.columna,
            "proveedor_id": str(prov.id),
            "precios": len(leidos),
            "con_archivo": adjunto is not None,
        },
    )
    await session.commit()
    return fila


async def _presupuesto(
    session: AsyncSession, pedido: PedidoModel, id_presupuesto: uuid.UUID
) -> PresupuestoModel:
    visibles = {p.id: p for p in await _presupuestos(session, pedido.id)}
    if id_presupuesto not in visibles:
        raise NoExiste("El presupuesto no está en este pedido.")
    return visibles[id_presupuesto]


async def corregir_presupuesto(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_presupuesto: uuid.UUID,
    *,
    fecha: date,
    precios: dict[uuid.UUID, str],
    condiciones: Condiciones = SIN_CONDICIONES,
    archivo: ArchivoRecibido | None = None,
) -> PresupuestoModel:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="corregir presupuestos")
    fila = await _presupuesto(session, pedido, id_presupuesto)
    if fila.origen == Origen.PROVEEDOR:
        raise CompraInvalida(
            "Este presupuesto lo cargó el proveedor con su enlace: Compras no le cambia los datos."
        )
    _validar_fecha_presupuesto(fecha)
    adjunto = _leer_archivo(archivo)
    leidos = _leer_precios(await _items(session, pedido.id), precios)
    anteriores = await guardar_precios(session, fila.id, leidos)
    fila.fecha = fecha
    _poner_condiciones(fila, validar_condiciones(condiciones, fecha))
    await guardar_archivo(session, fila.id, adjunto)
    pedido.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "compras.presupuesto.cambio",
        "pedido",
        str(pedido.id),
        {
            "columna": fila.columna,
            "antes": {str(k): str(v) for k, v in anteriores.items()},
            "despues": {str(k): str(v) for k, v in leidos.items()},
            "archivo_nuevo": adjunto is not None,
        },
    )
    await session.commit()
    return fila


async def quitar_presupuesto(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_presupuesto: uuid.UUID
) -> None:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    await _tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="quitar presupuestos")
    fila = await _presupuesto(session, pedido, id_presupuesto)
    anteriores = await guardar_precios(session, fila.id, {})
    archivo = await quitar_archivo(session, fila.id)
    await session.flush()
    await session.delete(fila)
    pedido.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "compras.presupuesto.baja",
        "pedido",
        str(pedido.id),
        {
            "columna": fila.columna,
            "proveedor_id": str(fila.proveedor_id),
            "origen": fila.origen,
            "precios": {str(k): str(v) for k, v in anteriores.items()},
            "archivo_sha256": archivo.sha256 if archivo is not None else None,
        },
    )
    await session.commit()


async def archivo_presupuesto(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_presupuesto: uuid.UUID
) -> ArchivoPresupuestoModel:
    pedido = await _pedido(session, id_pedido)
    await _visible(session, alcance, pedido)
    fila = await _presupuesto(session, pedido, id_presupuesto)
    archivo = await session.get(ArchivoPresupuestoModel, fila.id)
    if archivo is None:
        raise NoExiste("Ese presupuesto no tiene archivo.")
    await session.refresh(archivo, ["contenido"])
    return archivo


async def papeles_vencidos(
    session: AsyncSession, proveedores: Collection[uuid.UUID], hoy: date
) -> dict[uuid.UUID, list[str]]:
    """Avisos por papeles del registro de proveedores con la fecha pasada."""
    if not proveedores:
        return {}
    filas = await session.execute(
        select(
            ArchivoProveedorModel.proveedor_id,
            DocumentoRequeridoModel.nombre,
            ArchivoProveedorModel.vencimiento,
        )
        .join(
            DocumentoRequeridoModel,
            DocumentoRequeridoModel.id == ArchivoProveedorModel.documento_id,
        )
        .where(
            ArchivoProveedorModel.proveedor_id.in_(list(proveedores)),
            ArchivoProveedorModel.vigente.is_(True),
            ArchivoProveedorModel.vencimiento < hoy,
        )
        .order_by(ArchivoProveedorModel.vencimiento)
    )
    salida: dict[uuid.UUID, list[str]] = {}
    for proveedor, nombre, vencimiento in filas.tuples():
        if vencimiento is not None:
            salida.setdefault(proveedor, []).append(aviso_papel(nombre, vencimiento))
    return salida


# --- Cuadro comparativo y adjudicación ---------------------------------------------------------


def _cuadro(
    items: Sequence[ItemModel],
    presupuestos: Sequence[PresupuestoModel],
    precios: dict[tuple[uuid.UUID, uuid.UUID], Decimal],
) -> Cuadro:
    return armar_cuadro([(i.id, i.cantidad) for i in items], [p.id for p in presupuestos], precios)


async def adjudicar(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    elecciones: dict[uuid.UUID, tuple[uuid.UUID | None, str | None]],
    desiertos: Collection[uuid.UUID] = (),
    motivo_tipo: str = "",
    fojas: int,
) -> PedidoModel:
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    exp = await _tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="adjudicar")
    if await recepcion_abierta_hasta(session, pedido.id) is not None:
        raise CompraInvalida(
            "Todavía corre el plazo para recibir presupuestos: se adjudica cuando venza."
        )
    items = await _items(session, pedido.id)
    presupuestos = await _presupuestos(session, pedido.id)
    if not presupuestos:
        raise CompraInvalida("Cargá al menos un presupuesto antes de adjudicar.")
    # Al adjudicar, cada proveedor tiene que seguir inscripto.
    for p in presupuestos:
        prov = await session.get(ProveedorModel, p.proveedor_id)
        if prov is None or prov.estado != EstadoInscripcion.INSCRIPTO.value:
            raise CompraInvalida(
                f"{p.proveedor_nombre} ya no está inscripto en el registro: quitá su presupuesto."
            )
    precios = await _precios(session, [p.id for p in presupuestos])
    cuadro = _cuadro(items, presupuestos, precios)
    validas = validar_adjudicacion(
        cuadro,
        {k: (v[0], v[1]) for k, v in elecciones.items() if v[0] is not None},
        precios,
        desiertos,
    )
    por_eleccion = {e.item_id: e for e in validas}
    for i in items:
        e = por_eleccion.get(i.id)
        i.desierto = e is None
        i.presupuesto_adjudicado_id = e.presupuesto_id if e else None
        i.motivo_adjudicacion = e.motivo if e else ""
    totales = total_por_proveedor(validas, {i.id: i.cantidad for i in items}, precios)
    por_id = {p.id: p for p in presupuestos}
    resumen = "\n".join(
        f"Pres. {por_id[pid].columna}: {por_id[pid].proveedor_nombre}, {formatear_pesos(total)}"
        for pid, total in sorted(totales.items(), key=lambda t: por_id[t[0]].columna)
    )
    total = sum(totales.values(), Decimal("0.00"))
    excepciones = [e for e in validas if e.motivo]
    # Se importa acá porque ese caso de uso se apoya en este módulo.
    from municipal.modules.compras.application.contratacion import controlar_adjudicacion

    contratacion = await controlar_adjudicacion(
        session,
        alcance,
        pedido,
        total=total,
        ganadores={por_id[pid].proveedor_id for pid in totales},
        motivo=motivo_tipo,
    )
    texto = (
        f"Cuadro comparativo del pedido n.º {pedido.numero}/{pedido.anio}: "
        f"{len(presupuestos)} presupuesto(s), adjudicación por artículo.\n{resumen}\n"
        f"Total adjudicado: {formatear_pesos(total)}."
    )
    if contratacion:
        texto += f"\n{contratacion}"
    if excepciones:
        por_item = {i.id: i for i in items}
        texto += "\nNo se eligió el menor precio en: " + "; ".join(
            f"{por_item[e.item_id].descripcion} ({e.motivo})" for e in excepciones
        )
    sin_oferta = [i for i in items if i.desierto]
    if sin_oferta:
        texto += "\nDesiertos (nadie los cotizó): " + "; ".join(i.descripcion for i in sin_oferta)
    _anotar(session, alcance, exp, texto[:LARGO_ACTUACION], fojas)
    momento = ahora_utc()
    pedido.estado = EstadoPedido.ADJUDICADO
    pedido.adjudicado_en = momento
    pedido.adjudicado_por = _firma(alcance.actor)
    pedido.actualizado_en = momento
    _evento(
        session,
        alcance.actor,
        "compras.pedido.adjudicado",
        "pedido",
        str(pedido.id),
        {
            "total": str(total),
            "por_presupuesto": {str(por_id[k].columna): str(v) for k, v in totales.items()},
            "sin_menor_precio": len(excepciones),
            "desiertos": [i.orden for i in sin_oferta],
        },
    )
    await session.commit()
    return pedido


async def reabrir(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, *, motivo: str
) -> PedidoModel:
    """Compras reabre el cuadro (por ejemplo, para corregir un precio) mientras tiene el
    expediente. Queda una actuación con el motivo; la anterior sigue en el expediente."""
    pedido = await _pedido(session, id_pedido, para_actualizar=True)
    exp = await _tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.ADJUDICADO, accion="reabrir el cuadro")
    m = validar_motivo(motivo)
    # Con una preventiva vigente el importe ya está afectado en el presupuesto: primero la anula
    # Contaduría. Se importa acá porque el módulo de gasto depende de compras.
    from municipal.modules.gasto.infrastructure.models import PreventivaModel

    vigente = await session.scalar(
        select(func.count())
        .select_from(PreventivaModel)
        .where(PreventivaModel.pedido_id == pedido.id, PreventivaModel.anulada.is_(False))
    )
    if vigente:
        raise CompraInvalida(
            "El pedido ya tiene imputación preventiva: para reabrir el cuadro, Contaduría tiene "
            "que anularla primero."
        )
    for i in await _items(session, pedido.id):
        i.presupuesto_adjudicado_id = None
        i.motivo_adjudicacion = ""
        i.desierto = False
    expedientes.anotar(  # constancia sin foja
        session,
        alcance,
        exp,
        f"Se reabre el cuadro comparativo del pedido n.º {pedido.numero}/{pedido.anio}. "
        f"Motivo: {m}",
        0,
    )
    pedido.estado = EstadoPedido.CONFIRMADO
    pedido.adjudicado_en = None
    pedido.adjudicado_por = None
    pedido.actualizado_en = ahora_utc()
    _evento(
        session, alcance.actor, "compras.pedido.reabierto", "pedido", str(pedido.id), {"motivo": m}
    )
    await session.commit()
    return pedido


# --- Consulta ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DetallePedido:
    pedido: PedidoModel
    expediente: ExpedienteModel
    items: list[ItemModel]
    articulos: dict[uuid.UUID, ArticuloModel]
    presupuestos: list[PresupuestoModel]
    precios: dict[tuple[uuid.UUID, uuid.UUID], Decimal]
    cuadro: Cuadro
    adjudicado_por_presupuesto: dict[uuid.UUID, Decimal]
    puede_editar: bool  # la oficina que pide, en borrador, con el expediente
    puede_cotizar: bool  # Compras, confirmado, con el expediente
    rubro: str | None
    faltan: list[str]  # datos obligatorios sin cargar, mientras está en preparación
    recepcion_hasta: datetime | None  # plazo de presupuestos todavía abierto
    archivos: dict[uuid.UUID, str]  # nombre del presupuesto original, por presupuesto
    avisos: dict[uuid.UUID, list[str]]  # por presupuesto, mientras se cotiza


async def detalle(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> DetallePedido:
    pedido = await _pedido(session, id_pedido)
    await _visible(session, alcance, pedido)
    exp = await session.get(ExpedienteModel, pedido.expediente_id)
    assert exp is not None  # lo garantiza la clave foránea
    items = await _items(session, pedido.id)
    ids_art = [i.articulo_id for i in items if i.articulo_id is not None]
    articulos = (
        {
            a.id: a
            for a in (
                await session.execute(select(ArticuloModel).where(ArticuloModel.id.in_(ids_art)))
            ).scalars()
        }
        if ids_art
        else {}
    )
    presupuestos = await _presupuestos(session, pedido.id)
    precios = await _precios(session, [p.id for p in presupuestos])
    cuadro = _cuadro(items, presupuestos, precios)
    adjudicado: dict[uuid.UUID, Decimal] = {}
    for i in items:
        if i.presupuesto_adjudicado_id is not None:
            clave = (i.presupuesto_adjudicado_id, i.id)
            if clave in precios:
                adjudicado[i.presupuesto_adjudicado_id] = adjudicado.get(
                    i.presupuesto_adjudicado_id, Decimal("0.00")
                ) + importe_linea(i.cantidad, precios[clave])
    ids_pres = [p.id for p in presupuestos]
    archivos = {
        k: v
        for k, v in (
            await session.execute(
                select(
                    ArchivoPresupuestoModel.presupuesto_id, ArchivoPresupuestoModel.nombre
                ).where(ArchivoPresupuestoModel.presupuesto_id.in_(ids_pres))
            )
        ).tuples()
    }
    avisos: dict[uuid.UUID, list[str]] = {}
    if pedido.estado == EstadoPedido.CONFIRMADO:
        hoy = hoy_local(get_settings().municipio_timezone)
        papeles = await papeles_vencidos(session, {p.proveedor_id for p in presupuestos}, hoy)
        for p in presupuestos:
            validez = aviso_validez(p.valido_hasta, hoy)
            avisos[p.id] = ([validez] if validez else []) + papeles.get(p.proveedor_id, [])
    oficina, actua = await expedientes.donde_esta(session, alcance, exp.id)
    cfg = await configuracion(session)
    rubro = await session.get(RubroModel, pedido.rubro_id) if pedido.rubro_id else None
    return DetallePedido(
        pedido=pedido,
        expediente=exp,
        items=items,
        articulos=articulos,
        presupuestos=presupuestos,
        precios=precios,
        cuadro=cuadro,
        adjudicado_por_presupuesto=adjudicado,
        puede_editar=actua
        and oficina == pedido.oficina_solicitante
        and pedido.estado == EstadoPedido.BORRADOR,
        puede_cotizar=actua and oficina == cfg.oficina_compras,
        rubro=rubro.nombre if rubro is not None else None,
        faltan=await faltan_datos(session, pedido)
        if pedido.estado == EstadoPedido.BORRADOR
        else [],
        recepcion_hasta=await recepcion_abierta_hasta(session, pedido.id),
        archivos=archivos,
        avisos=avisos,
    )


@dataclass(frozen=True, slots=True)
class TotalProveedor:
    proveedor_id: uuid.UUID
    nombre: str
    total: Decimal


@dataclass(frozen=True, slots=True)
class Adjudicacion:
    """Lo adjudicado en el cuadro comparativo: lo usa la autorización del gasto."""

    pedido: PedidoModel
    por_proveedor: list[TotalProveedor]
    total: Decimal


async def adjudicacion(
    session: AsyncSession, id_pedido: uuid.UUID, para_actualizar: bool = False
) -> Adjudicacion:
    """Totales por proveedor del pedido, en el orden de las columnas. Sin controles de acceso:
    quien llama ya los hizo."""
    pedido = await _pedido(session, id_pedido, para_actualizar=para_actualizar)
    items = await _items(session, pedido.id)
    presupuestos = await _presupuestos(session, pedido.id)
    precios = await _precios(session, [p.id for p in presupuestos])
    totales: dict[uuid.UUID, Decimal] = {}
    for i in items:
        if i.presupuesto_adjudicado_id is not None:
            clave = (i.presupuesto_adjudicado_id, i.id)
            if clave in precios:
                totales[i.presupuesto_adjudicado_id] = totales.get(
                    i.presupuesto_adjudicado_id, Decimal("0.00")
                ) + importe_linea(i.cantidad, precios[clave])
    por_proveedor = [
        TotalProveedor(p.proveedor_id, p.proveedor_nombre, totales[p.id])
        for p in presupuestos
        if p.id in totales
    ]
    return Adjudicacion(
        pedido, por_proveedor, sum((t.total for t in por_proveedor), Decimal("0.00"))
    )


@dataclass(frozen=True, slots=True)
class Ganado:
    """Lo que ganó un proveedor: su presupuesto y los renglones con su precio."""

    presupuesto: PresupuestoModel
    renglones: list[tuple[ItemModel, Decimal]]


async def ganado_por_proveedor(
    session: AsyncSession, id_pedido: uuid.UUID
) -> dict[uuid.UUID, Ganado]:
    """Para la orden de compra. Sin controles de acceso: quien llama ya los hizo."""
    items = await _items(session, id_pedido)
    presupuestos = await _presupuestos(session, id_pedido)
    precios = await _precios(session, [p.id for p in presupuestos])
    salida: dict[uuid.UUID, Ganado] = {}
    for p in presupuestos:
        renglones = [
            (i, precios[(p.id, i.id)])
            for i in items
            if i.presupuesto_adjudicado_id == p.id and (p.id, i.id) in precios
        ]
        if renglones:
            salida[p.proveedor_id] = Ganado(p, renglones)
    return salida


async def pedido_de_expediente(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> PedidoModel | None:
    try:
        await expedientes.exigir_visible(session, alcance, id_expediente)
    except expedientes.NoExiste as exc:
        raise NoExiste(str(exc)) from exc
    except SinPermisoExpediente as exc:
        raise SinPermisoCompras(str(exc)) from exc
    return (
        await session.execute(select(PedidoModel).where(PedidoModel.expediente_id == id_expediente))
    ).scalar_one_or_none()


async def listar_pedidos(
    session: AsyncSession, alcance: Alcance, *, estado: str = "", limite: int = 200
) -> list[tuple[PedidoModel, ExpedienteModel]]:
    if not alcance.participa:
        raise SinPermisoCompras(expedientes.SIN_ACCESO)
    sentencia = select(PedidoModel, ExpedienteModel).join(
        ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id
    )
    condicion = expedientes.condicion_visibles(alcance)
    if condicion is not None:
        sentencia = sentencia.where(condicion)
    if estado:
        if estado not in {e.value for e in EstadoPedido}:
            raise CompraInvalida("Estado no válido.")
        sentencia = sentencia.where(PedidoModel.estado == estado)
    sentencia = sentencia.order_by(PedidoModel.actualizado_en.desc()).limit(limite)
    return [(p, e) for p, e in (await session.execute(sentencia)).tuples()]


async def contar_pendientes_compras(session: AsyncSession, alcance: Alcance) -> int:
    """Pedidos confirmados con el expediente en Compras (lo que Compras tiene para cotizar)."""
    cfg = await configuracion(session)
    if cfg.oficina_compras not in alcance.oficinas:
        return 0
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(PedidoModel)
                .join(ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id)
                .where(
                    PedidoModel.estado == EstadoPedido.CONFIRMADO,
                    ExpedienteModel.oficina_actual == cfg.oficina_compras,
                )
            )
        ).scalar_one()
    )
