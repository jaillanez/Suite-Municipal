"""Pedido de precios a proveedores: plazo, invitados, enlace personal y respuestas.

- Compras elige a quién le pide precio y hasta cuándo recibe, mientras tiene el expediente.
- El enlace personal se muestra una sola vez y solo se guarda su hash. Quien lo tiene puede mandar
  precios hasta el cierre, pero no ver los que ya se mandaron: así tampoco los ve Compras.
- El correo se manda solo si un administrador lo prendió en la configuración.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.compras.application import contratacion, servicio
from municipal.modules.compras.application.servicio import (
    ArchivoRecibido,
    NoExiste,
    Repetido,
    SinPermisoCompras,
)
from municipal.modules.compras.domain.cotizacion import (
    LARGO_CONDICIONES,
    LARGO_NO_COTIZA,
    Condiciones,
    Origen,
    Respuesta,
    respuesta,
    validar_cierre,
    validar_condiciones,
)
from municipal.modules.compras.domain.pdf_cotizacion import (
    CotizacionPdf,
    RenglonPdf,
    cotizacion_pdf,
)
from municipal.modules.compras.domain.reglas import (
    CompraInvalida,
    EstadoPedido,
    exigir_estado,
    validar_texto_opcional,
)
from municipal.modules.compras.infrastructure.models import (
    InvitacionModel,
    ItemModel,
    PedidoModel,
    PliegoModel,
    PresupuestoModel,
    SolicitudModel,
)
from municipal.modules.configuracion.application import servicio as parametros
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.expedientes.infrastructure.models import ExpedienteModel, OficinaModel
from municipal.modules.proveedores.domain.inscripcion import EstadoInscripcion
from municipal.modules.proveedores.infrastructure.models import (
    ProveedorModel,
    ProveedorRubroModel,
)
from municipal.shared.domain.tiempo import ahora_utc, hoy_local
from municipal.shared.infrastructure.correo import Mensaje

ACTOR_PORTAL = "portal-cotizaciones"


class EnlaceInvalido(LookupError):
    """El enlace no existe o se reemplazó por otro."""


# --- Consulta ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Invitado:
    invitacion: InvitacionModel
    respuesta: Respuesta
    presupuesto: PresupuestoModel | None  # sin precios: solo cuándo y cómo llegó


@dataclass(frozen=True, slots=True)
class Invitable:
    proveedor: ProveedorModel
    del_rubro: bool
    avisos: list[str]


@dataclass(frozen=True, slots=True)
class Cotizacion:
    solicitud: SolicitudModel | None
    abierta: bool
    invitados: list[Invitado]
    invitables: list[Invitable]
    puede: bool  # Compras, con el expediente y el pedido confirmado
    por_correo: bool


async def _invitaciones(session: AsyncSession, id_pedido: uuid.UUID) -> list[InvitacionModel]:
    consulta = (
        select(InvitacionModel)
        .where(InvitacionModel.pedido_id == id_pedido)
        .order_by(InvitacionModel.proveedor_nombre, InvitacionModel.id)
    )
    return list((await session.execute(consulta)).scalars())


async def _presupuestos_por_proveedor(
    session: AsyncSession, id_pedido: uuid.UUID
) -> dict[uuid.UUID, PresupuestoModel]:
    todos = await servicio._presupuestos(session, id_pedido, con_cerrados=True)
    return {p.proveedor_id: p for p in todos}


async def consultar(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> Cotizacion:
    pedido = await servicio._pedido(session, id_pedido)
    await servicio._visible(session, alcance, pedido)
    cfg = await servicio.configuracion(session)
    oficina, actua = await expedientes.donde_esta(session, alcance, pedido.expediente_id)
    puede = actua and oficina == cfg.oficina_compras and pedido.estado == EstadoPedido.CONFIRMADO
    solicitud = await session.get(SolicitudModel, pedido.id)
    abierta = solicitud is not None and solicitud.cierre_en > ahora_utc()
    presupuestos = await _presupuestos_por_proveedor(session, pedido.id)
    invitaciones = await _invitaciones(session, pedido.id)
    invitables: list[Invitable] = []
    if puede:
        del_rubro: set[uuid.UUID] = set()
        if pedido.rubro_id is not None:
            del_rubro = set(
                (
                    await session.execute(
                        select(ProveedorRubroModel.proveedor_id).where(
                            ProveedorRubroModel.rubro_id == pedido.rubro_id
                        )
                    )
                ).scalars()
            )
        fuera = {i.proveedor_id for i in invitaciones} | set(presupuestos)
        inscriptos = [
            p
            for p in (
                await session.execute(
                    select(ProveedorModel)
                    .where(ProveedorModel.estado == EstadoInscripcion.INSCRIPTO.value)
                    .order_by(ProveedorModel.razon_social)
                )
            ).scalars()
            if p.id not in fuera
        ]
        hoy = hoy_local(get_settings().municipio_timezone)
        papeles = await servicio.papeles_vencidos(session, {p.id for p in inscriptos}, hoy)
        invitables = sorted(
            (Invitable(p, p.id in del_rubro, papeles.get(p.id, [])) for p in inscriptos),
            key=lambda i: not i.del_rubro,
        )
    return Cotizacion(
        solicitud=solicitud,
        abierta=abierta,
        invitados=[
            Invitado(
                i,
                respuesta(
                    hay_presupuesto=i.proveedor_id in presupuestos,
                    no_cotiza=i.no_cotiza_en is not None,
                    abierta=abierta,
                ),
                presupuestos.get(i.proveedor_id),
            )
            for i in invitaciones
        ],
        invitables=invitables,
        puede=puede,
        por_correo=cfg.invitar_por_correo,
    )


# --- Lo que hace Compras -----------------------------------------------------------------------


async def _tomar(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> PedidoModel:
    pedido = await servicio._pedido(session, id_pedido, para_actualizar=True)
    await servicio._tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="pedir precios")
    return pedido


async def pedir_precios(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    cierre: datetime,
    condiciones: str,
    proveedores: Sequence[uuid.UUID],
) -> SolicitudModel:
    """Fija (o cambia) el plazo y las condiciones, y suma invitados."""
    pedido = await _tomar(session, alcance, id_pedido)
    momento = ahora_utc()
    solicitud = await session.get(SolicitudModel, pedido.id, populate_existing=True)
    invitados = await _invitaciones(session, pedido.id)
    cierre = validar_cierre(
        cierre,
        actual=solicitud.cierre_en if solicitud else None,
        ahora=momento,
        hay_cerrados=any(i.respondida_en is not None for i in invitados),
    )
    texto = validar_texto_opcional(condiciones, "las condiciones", LARGO_CONDICIONES)
    nuevos = list(dict.fromkeys(proveedores))
    if solicitud is None:
        await contratacion.exigir_pliego(session, pedido.id)
    if solicitud is None and not nuevos:
        raise CompraInvalida("Elegí al menos un proveedor para pedirle precio.")
    antes = (
        None
        if solicitud is None
        else {"cierre": solicitud.cierre_en.isoformat(), "condiciones": solicitud.condiciones}
    )
    if solicitud is None:
        solicitud = SolicitudModel(
            pedido_id=pedido.id, creada_en=momento, creada_por=servicio._firma(alcance.actor)
        )
        session.add(solicitud)
    solicitud.cierre_en, solicitud.condiciones = cierre, texto
    solicitud.actualizado_en = momento
    await session.flush()

    presupuestos = await _presupuestos_por_proveedor(session, pedido.id)
    ya = {i.proveedor_id for i in invitados}
    ocupan = {i.proveedor_id for i in invitados if i.no_cotiza_en is None} | set(presupuestos)
    maximo = (await servicio.configuracion(session)).max_presupuestos
    if len(ocupan | set(nuevos)) > maximo and nuevos:
        raise CompraInvalida(
            f"El cuadro comparativo admite hasta {maximo} presupuestos: invitá a menos proveedores "
            "o pedile a un administrador que suba el máximo en Configuración."
        )
    for id_proveedor in nuevos:
        prov = await session.get(ProveedorModel, id_proveedor)
        if prov is None or prov.estado != EstadoInscripcion.INSCRIPTO.value:
            raise CompraInvalida("Solo se invita a proveedores inscriptos en el registro.")
        if prov.id in ya:
            raise Repetido(f"{prov.razon_social} ya está invitado.")
        if prov.id in presupuestos:
            raise Repetido(f"{prov.razon_social} ya tiene su presupuesto cargado.")
        session.add(
            InvitacionModel(
                id=uuid.uuid7(),
                pedido_id=pedido.id,
                proveedor_id=prov.id,
                proveedor_nombre=prov.razon_social[:200],
                creada_en=momento,
                creada_por=servicio._firma(alcance.actor),
                no_cotiza_motivo="",
            )
        )
    pedido.actualizado_en = momento
    servicio._evento(
        session,
        alcance.actor,
        "compras.cotizacion.pedido",
        "pedido",
        str(pedido.id),
        {
            "antes": antes,
            "cierre": cierre.isoformat(),
            "condiciones": texto,
            "invitados_nuevos": [str(p) for p in nuevos],
        },
    )
    await session.commit()
    return solicitud


async def _invitacion(
    session: AsyncSession, pedido: PedidoModel, id_invitacion: uuid.UUID
) -> InvitacionModel:
    fila = await session.get(InvitacionModel, id_invitacion, populate_existing=True)
    if fila is None or fila.pedido_id != pedido.id:
        raise NoExiste("Ese proveedor no está invitado en este pedido.")
    return fila


async def quitar_invitado(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_invitacion: uuid.UUID
) -> None:
    pedido = await _tomar(session, alcance, id_pedido)
    fila = await _invitacion(session, pedido, id_invitacion)
    presupuestos = await _presupuestos_por_proveedor(session, pedido.id)
    if fila.respondida_en or fila.no_cotiza_en or fila.proveedor_id in presupuestos:
        raise CompraInvalida("Ese proveedor ya contestó: su respuesta queda registrada.")
    await session.delete(fila)
    pedido.actualizado_en = ahora_utc()
    servicio._evento(
        session,
        alcance.actor,
        "compras.cotizacion.invitado_quitado",
        "pedido",
        str(pedido.id),
        {"proveedor_id": str(fila.proveedor_id)},
    )
    await session.commit()


async def anotar_no_cotiza(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID,
    *,
    motivo: str,
) -> None:
    """Compras anota que el proveedor avisó (por teléfono, en persona) que no cotiza."""
    pedido = await _tomar(session, alcance, id_pedido)
    fila = await _invitacion(session, pedido, id_invitacion)
    if fila.proveedor_id in await _presupuestos_por_proveedor(session, pedido.id):
        raise CompraInvalida("Ese proveedor ya presentó su presupuesto.")
    fila.no_cotiza_en = ahora_utc()
    fila.no_cotiza_motivo = validar_texto_opcional(motivo, "el motivo", LARGO_NO_COTIZA)
    pedido.actualizado_en = ahora_utc()
    servicio._evento(
        session,
        alcance.actor,
        "compras.cotizacion.no_cotiza",
        "pedido",
        str(pedido.id),
        {"proveedor_id": str(fila.proveedor_id), "motivo": fila.no_cotiza_motivo},
    )
    await session.commit()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _enlace_nuevo(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID,
    *,
    medio: str,
) -> tuple[PedidoModel, SolicitudModel, InvitacionModel, str]:
    """Token nuevo: el enlace anterior deja de servir."""
    pedido = await _tomar(session, alcance, id_pedido)
    fila = await _invitacion(session, pedido, id_invitacion)
    solicitud = await session.get(SolicitudModel, pedido.id)
    assert solicitud is not None  # lo garantiza la clave foránea
    if solicitud.cierre_en <= ahora_utc():
        raise CompraInvalida("El plazo para recibir presupuestos ya venció.")
    presupuestos = await _presupuestos_por_proveedor(session, pedido.id)
    previo = presupuestos.get(fila.proveedor_id)
    if previo is not None and previo.origen == Origen.COMPRAS:
        raise CompraInvalida("Compras ya cargó el presupuesto de ese proveedor.")
    token = secrets.token_urlsafe(32)
    fila.enlace_hash, fila.enlace_en = _hash(token), ahora_utc()
    servicio._evento(
        session,
        alcance.actor,
        "compras.cotizacion.enlace",
        "pedido",
        str(pedido.id),
        {"proveedor_id": str(fila.proveedor_id), "medio": medio},
    )
    return pedido, solicitud, fila, f"{cfg.web_url.rstrip('/')}/cotizar/{token}"


async def generar_enlace(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID,
) -> str:
    _, _, _, enlace = await _enlace_nuevo(
        session, cfg, alcance, id_pedido, id_invitacion, medio="a mano"
    )
    await session.commit()
    return enlace


async def preparar_correo(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID,
) -> Mensaje:
    """Arma el correo con un enlace nuevo. Se manda después de confirmar la transacción."""
    if not (await servicio.configuracion(session)).invitar_por_correo:
        raise CompraInvalida(
            "El envío por correo está apagado: lo prende un administrador en Configuración."
        )
    pedido, solicitud, fila, enlace = await _enlace_nuevo(
        session, cfg, alcance, id_pedido, id_invitacion, medio="correo"
    )
    prov = await session.get(ProveedorModel, fila.proveedor_id)
    assert prov is not None  # lo garantiza la clave foránea
    cierre = solicitud.cierre_en.astimezone(ZoneInfo(cfg.municipio_timezone))
    organismo = await _organismo(session)
    numero = f"{pedido.numero}/{pedido.anio}"
    texto = (
        f"Hola, {fila.proveedor_nombre}.\n\n{organismo} te pide precio para el pedido de "
        f"cotización n.º {numero}.\n\nEn este enlace están los artículos y podés cargar tus "
        f"precios hasta el {cierre:%d/%m/%Y} a las {cierre:%H:%M}:\n{enlace}\n\n"
        "Los precios se abren recién cuando vence el plazo. Si no vas a cotizar, avisanos desde el "
        "mismo enlace.\n\nEl enlace es personal: no lo compartas.\n\n"
        "Este correo se envió automáticamente; no lo respondas."
    )
    destinatario = prov.email
    await session.commit()
    return Mensaje(destinatario, f"Pedido de cotización n.º {numero}", texto)


async def marcar_enviada(session: AsyncSession, id_invitacion: uuid.UUID) -> None:
    fila = await session.get(InvitacionModel, id_invitacion)
    if fila is not None:
        fila.enviada_en = ahora_utc()
        await session.commit()


# --- PDF ---------------------------------------------------------------------------------------


async def _organismo(session: AsyncSession) -> str:
    valores = {p.definicion.clave: p.valor for p in await parametros.listar(session, True)}
    nombre = valores.get("municipio_nombre") or ""
    return f"Municipalidad de {nombre}" if nombre else "Municipalidad"


async def pdf(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_invitacion: uuid.UUID | None,
) -> tuple[str, bytes]:
    pedido = await servicio._pedido(session, id_pedido)
    await servicio._visible(session, alcance, pedido)
    if pedido.estado == EstadoPedido.BORRADOR:
        raise CompraInvalida("El pedido todavía está en preparación.")
    exp = await session.get(ExpedienteModel, pedido.expediente_id)
    assert exp is not None  # lo garantiza la clave foránea
    solicitud = await session.get(SolicitudModel, pedido.id)
    proveedor = (
        (await _invitacion(session, pedido, id_invitacion)).proveedor_nombre
        if id_invitacion is not None
        else None
    )
    oficina = await session.get(
        OficinaModel, (await servicio.configuracion(session)).oficina_compras
    )
    numero = f"{pedido.numero}/{pedido.anio}"
    contenido = cotizacion_pdf(
        CotizacionPdf(
            organismo=await _organismo(session),
            oficina=oficina.nombre if oficina else "Compras",
            numero=numero,
            expediente=identificacion(exp.numero, exp.letra, exp.anio),
            fecha=hoy_local(cfg.municipio_timezone),
            cierre=solicitud.cierre_en.astimezone(ZoneInfo(cfg.municipio_timezone))
            if solicitud
            else None,
            proveedor=proveedor,
            lugar_entrega=pedido.lugar_entrega,
            fecha_necesaria=pedido.fecha_necesaria,
            condiciones=solicitud.condiciones if solicitud else "",
            pliegos=tuple(p.descripcion for p in await contratacion._pliegos(session, pedido.id)),
            renglones=tuple(
                RenglonPdf(i.orden, i.descripcion, servicio._cantidad_legible(i.cantidad), i.unidad)
                for i in await servicio._items(session, pedido.id)
            ),
        )
    )
    return f"pedido-cotizacion-{pedido.numero}-{pedido.anio}.pdf", contenido


# --- Lo que hace el proveedor con su enlace ------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VistaProveedor:
    pedido: PedidoModel
    solicitud: SolicitudModel
    invitacion: InvitacionModel
    items: list[ItemModel]
    abierta: bool
    presentado_en: datetime | None  # nunca los precios: se abren al cierre
    cargado_por_compras: bool
    pliegos: list[PliegoModel]


async def _por_enlace(session: AsyncSession, token: str) -> InvitacionModel:
    fila = await session.scalar(
        select(InvitacionModel).where(InvitacionModel.enlace_hash == _hash(token))
    )
    if fila is None:
        raise EnlaceInvalido()
    return fila


async def ver_por_enlace(session: AsyncSession, token: str) -> VistaProveedor:
    fila = await _por_enlace(session, token)
    pedido = await servicio._pedido(session, fila.pedido_id)
    solicitud = await session.get(SolicitudModel, pedido.id)
    assert solicitud is not None  # lo garantiza la clave foránea
    previo = (await _presupuestos_por_proveedor(session, pedido.id)).get(fila.proveedor_id)
    return VistaProveedor(
        pedido=pedido,
        solicitud=solicitud,
        invitacion=fila,
        items=await servicio._items(session, pedido.id),
        abierta=solicitud.cierre_en > ahora_utc() and pedido.estado == EstadoPedido.CONFIRMADO,
        presentado_en=previo.cargado_en if previo is not None else None,
        cargado_por_compras=previo is not None and previo.origen == Origen.COMPRAS,
        pliegos=await contratacion._pliegos(session, pedido.id),
    )


async def pliego_por_enlace(session: AsyncSession, token: str, id_pliego: uuid.UUID) -> PliegoModel:
    """El pliego lo baja cualquiera que tenga un enlace vigente de ese pedido."""
    fila = await _por_enlace(session, token)
    pliego = await contratacion._pliego(session, fila.pedido_id, id_pliego)
    await session.refresh(pliego, ["contenido"])
    return pliego


async def _tomar_por_enlace(
    session: AsyncSession, token: str
) -> tuple[PedidoModel, InvitacionModel, ProveedorModel, PresupuestoModel | None]:
    """Bloquea el pedido y controla de nuevo el enlace, el plazo y la inscripción."""
    id_pedido = (await _por_enlace(session, token)).pedido_id
    pedido = await servicio._pedido(session, id_pedido, para_actualizar=True)
    fila = await _por_enlace(session, token)
    cierre = await servicio.recepcion_abierta_hasta(session, pedido.id)
    if cierre is None or pedido.estado != EstadoPedido.CONFIRMADO:
        raise CompraInvalida("El plazo para mandar presupuestos ya venció.")
    prov = await session.get(ProveedorModel, fila.proveedor_id)
    if prov is None or prov.estado != EstadoInscripcion.INSCRIPTO.value:
        raise SinPermisoCompras(
            "Tu inscripción en el registro de proveedores no está vigente. Comunicate con Compras."
        )
    previo = (await _presupuestos_por_proveedor(session, pedido.id)).get(prov.id)
    if previo is not None and previo.origen == Origen.COMPRAS:
        raise Repetido("Compras ya cargó tu presupuesto. Si hay que corregirlo, avisales.")
    return pedido, fila, prov, previo


def _evento_portal(
    session: AsyncSession, accion: str, id_pedido: uuid.UUID, datos: dict[str, object]
) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=ACTOR_PORTAL,
            accion=accion,
            entidad="pedido",
            entidad_id=str(id_pedido),
            datos=datos,
        ),
    )


async def presentar(
    session: AsyncSession,
    cfg: Settings,
    token: str,
    *,
    precios: dict[uuid.UUID, str],
    condiciones: Condiciones,
    archivo: ArchivoRecibido | None,
) -> None:
    """El proveedor manda (o reemplaza entero) su presupuesto antes del cierre."""
    pedido, fila, prov, previo = await _tomar_por_enlace(session, token)
    adjunto = servicio._leer_archivo(archivo)
    leidos = servicio._leer_precios(await servicio._items(session, pedido.id), precios)
    hoy = hoy_local(cfg.municipio_timezone)
    validas = validar_condiciones(condiciones, hoy)
    momento = ahora_utc()
    if previo is None:
        previo = await servicio.nuevo_presupuesto(
            session,
            pedido,
            prov,
            fecha=hoy,
            condiciones=validas,
            origen=Origen.PROVEEDOR,
            cargado_por="el proveedor, con su enlace",
        )
    else:
        previo.fecha, previo.cargado_en = hoy, momento
        servicio._poner_condiciones(previo, validas)
        if adjunto is None:
            await servicio.quitar_archivo(session, previo.id)
    reemplazo = fila.respondida_en is not None
    await servicio.guardar_precios(session, previo.id, leidos)
    await servicio.guardar_archivo(session, previo.id, adjunto)
    fila.respondida_en, fila.no_cotiza_en, fila.no_cotiza_motivo = momento, None, ""
    pedido.actualizado_en = momento
    # Sin los precios: están cerrados hasta que venza el plazo, también en la auditoría.
    _evento_portal(
        session,
        "compras.cotizacion.presentada",
        pedido.id,
        {
            "proveedor_id": str(prov.id),
            "precios": len(leidos),
            "reemplazo": reemplazo,
            "con_archivo": adjunto is not None,
        },
    )
    await session.commit()


async def avisar_no_cotiza(session: AsyncSession, token: str, *, motivo: str) -> None:
    pedido, fila, prov, previo = await _tomar_por_enlace(session, token)
    if previo is not None:
        raise CompraInvalida("Ya mandaste tu presupuesto para este pedido.")
    fila.no_cotiza_en = ahora_utc()
    fila.no_cotiza_motivo = validar_texto_opcional(motivo, "el motivo", LARGO_NO_COTIZA)
    pedido.actualizado_en = ahora_utc()
    _evento_portal(
        session,
        "compras.cotizacion.no_cotiza",
        pedido.id,
        {"proveedor_id": str(prov.id), "motivo": fila.no_cotiza_motivo},
    )
    await session.commit()
