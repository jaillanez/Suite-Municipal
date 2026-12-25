"""El inspector: quién es, su credencial, lo que lleva en el celular, su ruta y sus visitas.

Un inspector no necesita integrar la oficina de Comercio: se lo reconoce por el correo con el que
ingresa y solo alcanza su propia ruta. Todo lo que manda puede llegar tarde o repetido (trabaja
sin señal), así que cada operación se puede repetir sin duplicar nada.

Lo que viaja al celular es SOLO actividad comercial y calles: nada de vecinos, tarjetas, puntos ni
deudas. ``CAMPOS_COMERCIO`` es la lista permitida y una prueba la controla.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from municipal.config import get_settings
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.habilitaciones.application import rutas
from municipal.modules.habilitaciones.application.padron import (
    domicilio_de,
    nombre_de,
    validar_foto,
)
from municipal.modules.habilitaciones.application.servicio import (
    NoExiste,
    Repetido,
    SinPermiso,
    _guardar,
    _historial,
    _nombre,
    aplicar_inspeccion,
    configuracion,
    exigir_opera,
    exigir_ve,
    parametros,
)
from municipal.modules.habilitaciones.domain.reglas import EstadoHabilitacion, HabilitacionInvalida
from municipal.modules.habilitaciones.domain.relevamiento import (
    FirmaEstado,
    Respuesta,
    TipoFoto,
    limpiar_nota,
    validar_clave,
    validar_firma,
)
from municipal.modules.habilitaciones.domain.ruta import EstadoRuta, ResultadoParada
from municipal.modules.habilitaciones.infrastructure.models import (
    CalleModel,
    ConfiguracionModel,
    DerivacionModel,
    FotoRelevamientoModel,
    HabilitacionModel,
    InspectorModel,
    ItemControlModel,
    PadronModel,
    ParadaModel,
    RelevamientoModel,
    RutaModel,
    VarianteCalleModel,
)
from municipal.modules.identidad.domain.actor import Actor
from municipal.shared.domain.tiempo import ahora_utc, fecha_local

CREDENCIAL_DIAS = 365
FOTO_CREDENCIAL_MAX = 5 * 1024 * 1024
FOTO_VISITA_MAX = 8 * 1024 * 1024
MAX_DATOS = 20_000
NO_ES_INSPECTOR = "Tu usuario no está habilitado como inspector. Pedíselo a Comercio."
CAMPOS_COMERCIO = (
    "id",
    "inscripto",
    "relevado",
    "inscripcion",
    "cuit",
    "nombre",
    "titular",
    "domicilio",
    "rubro",
    "texto",
)


# --- Quiénes son (lo administra Comercio) --------------------------------------------------------


async def listar(session: AsyncSession, alcance: Alcance) -> list[InspectorModel]:
    await exigir_ve(session, alcance)
    return list(
        await session.scalars(select(InspectorModel).order_by(func.lower(InspectorModel.nombre)))
    )


async def guardar(
    session: AsyncSession,
    alcance: Alcance,
    id_inspector: uuid.UUID | None,
    *,
    nombre: str,
    email: str,
    activo: bool,
) -> InspectorModel:
    await exigir_opera(session, alcance)
    limpio = _nombre(nombre, 120)
    correo = (email or "").strip().lower()
    if correo and ("@" not in correo or len(correo) > 254 or " " in correo):
        raise HabilitacionInvalida("Revisá el correo.")
    if id_inspector is None:
        if not correo:
            raise HabilitacionInvalida("Escribí el correo con el que ingresa.")
        i = InspectorModel(id=uuid.uuid4(), foto_tipo="")
        session.add(i)
    else:
        encontrado = await session.get(InspectorModel, id_inspector, with_for_update=True)
        if encontrado is None:
            raise NoExiste("El inspector no existe.")
        i = encontrado
    i.nombre, i.email, i.activo = limpio, correo, activo
    if not activo:  # la credencial deja de valer en el momento
        i.credencial_codigo = i.credencial_vence_en = None
    i.actualizado_en, i.actualizado_por = ahora_utc(), _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "habilitaciones.inspector",
        "inspector",
        str(i.id),
        {"nombre": limpio, "activo": activo},
    )
    await _guardar(session, "Ese correo ya es de otro inspector.")
    return i


async def revocar_credencial(
    session: AsyncSession, alcance: Alcance, id_inspector: uuid.UUID
) -> None:
    """El QR que circula deja de valer. Al volver a abrirla, el inspector recibe uno nuevo."""
    await exigir_opera(session, alcance)
    i = await session.get(InspectorModel, id_inspector, with_for_update=True)
    if i is None:
        raise NoExiste("El inspector no existe.")
    i.credencial_codigo = i.credencial_vence_en = None
    _evento(
        session, alcance.actor, "habilitaciones.credencial_revocada", "inspector", str(i.id), {}
    )
    await session.commit()


async def yo(session: AsyncSession, actor: Actor) -> InspectorModel | None:
    # Igual que con las oficinas: solo vale un correo que el proveedor de identidad verificó.
    correo = actor.email.strip().lower() if actor.email_verificado else ""
    if not correo:
        return None
    fila: InspectorModel | None = await session.scalar(
        select(InspectorModel).where(
            InspectorModel.email == correo, InspectorModel.activo.is_(True)
        )
    )
    return fila


async def exigir_inspector(session: AsyncSession, actor: Actor) -> InspectorModel:
    i = await yo(session, actor)
    if i is None:
        raise SinPermiso(NO_ES_INSPECTOR)
    return i


# --- Credencial ----------------------------------------------------------------------------------


async def credencial(session: AsyncSession, actor: Actor) -> InspectorModel:
    """La emite la primera vez y la renueva cuando vence."""
    i = await exigir_inspector(session, actor)
    await session.refresh(i, with_for_update=True)
    ahora = ahora_utc()
    vencida = i.credencial_vence_en is None or i.credencial_vence_en <= ahora
    if i.credencial_codigo is None or vencida:
        i.credencial_codigo = secrets.token_urlsafe(32)
        i.credencial_vence_en = ahora + timedelta(days=CREDENCIAL_DIAS)
        _evento(session, actor, "habilitaciones.credencial_emitida", "inspector", str(i.id), {})
        await session.commit()
    return i


async def guardar_foto_credencial(session: AsyncSession, actor: Actor, contenido: bytes) -> None:
    i = await exigir_inspector(session, actor)
    i.foto_tipo = validar_foto(contenido, FOTO_CREDENCIAL_MAX)
    i.foto = contenido
    _evento(session, actor, "habilitaciones.credencial_foto", "inspector", str(i.id), {})
    await session.commit()


async def verificar_credencial(session: AsyncSession, codigo: str) -> InspectorModel:
    """Pública: cualquiera escanea el QR. Una credencial vencida o anulada no dice de quién era."""
    i = await session.scalar(
        select(InspectorModel)
        .where(InspectorModel.credencial_codigo == codigo, InspectorModel.activo.is_(True))
        .options(undefer(InspectorModel.foto))
    )
    if i is None or i.credencial_vence_en is None or i.credencial_vence_en <= ahora_utc():
        raise NoExiste("Esta credencial no es válida o ya venció.")
    return i


# --- Lista de control y descargo -----------------------------------------------------------------


async def items_control(
    session: AsyncSession, solo_activos: bool = False
) -> list[ItemControlModel]:
    consulta = select(ItemControlModel).order_by(ItemControlModel.orden, ItemControlModel.texto)
    if solo_activos:
        consulta = consulta.where(ItemControlModel.activo.is_(True))
    return list(await session.scalars(consulta))


async def guardar_item(
    session: AsyncSession,
    alcance: Alcance,
    id_item: uuid.UUID | None,
    *,
    texto: str,
    orden: int,
    activo: bool,
) -> ItemControlModel:
    await exigir_opera(session, alcance)
    limpio = _nombre(texto, 200)
    if not 0 <= orden <= 999:
        raise HabilitacionInvalida("El orden va de 0 a 999.")
    if id_item is None:
        i = ItemControlModel(id=uuid.uuid4(), creado_en=ahora_utc())
        session.add(i)
    else:
        encontrado = await session.get(ItemControlModel, id_item)
        if encontrado is None:
            raise NoExiste("Ese control no existe.")
        i = encontrado
    i.texto, i.orden, i.activo = limpio, orden, activo
    _evento(
        session,
        alcance.actor,
        "habilitaciones.item_control",
        "item_control",
        str(i.id),
        {"texto": limpio, "activo": activo},
    )
    await session.commit()
    return i


async def guardar_descargo(
    session: AsyncSession,
    alcance: Alcance,
    *,
    oficina: str,
    horario: str,
    contacto: str,
    sin_senal_horas: int,
) -> ConfiguracionModel:
    cfg = (await exigir_opera(session, alcance)).config
    if not 1 <= sin_senal_horas <= 72:
        raise HabilitacionInvalida("Las horas sin señal van de 1 a 72.")
    cfg.descargo_oficina = " ".join(oficina.split())[:200]
    cfg.descargo_horario = " ".join(horario.split())[:200]
    cfg.descargo_contacto = " ".join(contacto.split())[:200]
    cfg.inspector_sin_senal_horas = sin_senal_horas
    _evento(
        session,
        alcance.actor,
        "habilitaciones.descargo",
        "configuracion",
        "1",
        {"oficina": cfg.descargo_oficina, "sin_senal_horas": sin_senal_horas},
    )
    await session.commit()
    return cfg


# --- Lo que lleva en el celular ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Paquete:
    version: str
    datos: dict[str, Any]


async def paquete(session: AsyncSession, actor: Actor) -> Paquete:
    """La versión sale del contenido: si nada cambió, el celular no vuelve a bajarlo."""
    await exigir_inspector(session, actor)
    cfg = await configuracion(session)
    comercios = [
        {
            "id": str(c.id),
            "inscripto": not c.posible_nuevo,
            "relevado": c.investigado,
            "inscripcion": c.inscripcion_visible,
            "cuit": c.cuit,
            "nombre": nombre_de(c),
            "titular": c.nombre_titular,
            "domicilio": domicilio_de(c),
            "rubro": c.rubro,
            "texto": c.busqueda,
        }
        for c in await session.scalars(select(PadronModel).order_by(PadronModel.id))
    ]
    calles = [
        {
            "id": str(c.id),
            "nombre": c.nombre,
            "nombre_normalizado": c.nombre_normalizado,
            "cardinal": c.cardinal,
        }
        for c in await session.scalars(
            select(CalleModel).where(CalleModel.activa.is_(True)).order_by(CalleModel.id)
        )
    ]
    variantes = [
        {"calle_id": str(v.calle_id), "normalizada": v.normalizada}
        for v in await session.scalars(select(VarianteCalleModel).order_by(VarianteCalleModel.id))
    ]
    datos = {
        "comercios": comercios,
        "calles": calles,
        "variantes": variantes,
        "control": [
            {"id": str(i.id), "texto": i.texto, "orden": i.orden}
            for i in await items_control(session, solo_activos=True)
        ],
        "descargo": {
            "oficina": cfg.descargo_oficina,
            "horario": cfg.descargo_horario,
            "contacto": cfg.descargo_contacto,
        },
        "sin_senal_horas": cfg.inspector_sin_senal_horas,
    }
    canonico = json.dumps(datos, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return Paquete(hashlib.sha256(canonico.encode()).hexdigest(), datos)


# --- Su ruta -------------------------------------------------------------------------------------


async def _mi_ruta(
    session: AsyncSession, inspector: InspectorModel, *, bloquear: bool = False
) -> RutaModel | None:
    consulta = (
        select(RutaModel)
        .where(RutaModel.inspector_id == inspector.id, RutaModel.fecha == _hoy())
        # Si hubo dos en el día, la que sigue abierta.
        .order_by((RutaModel.estado == EstadoRuta.CERRADA.value).asc(), RutaModel.creada_en.desc())
        .limit(1)
    )
    fila: RutaModel | None = await session.scalar(
        consulta.with_for_update() if bloquear else consulta
    )
    return fila


async def mi_ruta(session: AsyncSession, actor: Actor) -> rutas.Ruta | None:
    r = await _mi_ruta(session, await exigir_inspector(session, actor))
    return await rutas.ver(session, r.id) if r else None


async def iniciar(session: AsyncSession, actor: Actor) -> rutas.Ruta:
    r = await _mi_ruta(session, await exigir_inspector(session, actor), bloquear=True)
    if r is None:
        raise NoExiste("No tenés una ruta para hoy.")
    if r.estado == EstadoRuta.CERRADA.value:
        raise HabilitacionInvalida("La ruta de hoy ya está cerrada.")
    if r.estado != EstadoRuta.EN_CURSO.value:
        r.estado = EstadoRuta.EN_CURSO.value
        _evento(session, actor, "habilitaciones.ruta_iniciada", "ruta", str(r.id), {})
        await session.commit()
    return await rutas.ver(session, r.id)


async def marcar(
    session: AsyncSession,
    actor: Actor,
    id_parada: uuid.UUID,
    *,
    resultado: ResultadoParada,
    conforme: bool | None,
    observaciones: str,
    clave_visita: str,
    marcada_en: datetime | None,
) -> ParadaModel:
    """Qué pasó en una parada. Si es una inspección con resultado, el trámite avanza solo."""
    inspector = await exigir_inspector(session, actor)
    p = await session.get(ParadaModel, id_parada, with_for_update=True)
    ruta = await session.get(RutaModel, p.ruta_id, with_for_update=True) if p else None
    if p is None or ruta is None or ruta.inspector_id != inspector.id:
        raise NoExiste("Esa parada no es de tu ruta.")
    obs = (observaciones or "").strip()[:4000]
    if conforme is not None and (
        p.habilitacion_id is None or resultado is not ResultadoParada.VISITADA
    ):
        raise HabilitacionInvalida("El resultado va solo en una inspección que se hizo.")
    visita = await _visita_propia(session, inspector, clave_visita) if clave_visita else None
    id_visita = visita.id if visita else p.relevamiento_id
    igual = (p.resultado, p.conforme, p.observaciones) == (resultado.value, conforme, obs)
    if igual and id_visita == p.relevamiento_id:
        return p  # un reintento
    if ruta.estado == EstadoRuta.CERRADA.value:
        raise HabilitacionInvalida(
            "La ruta ya está cerrada. Pedile a Comercio que la reabra para mandar esto."
        )
    momento = _momento(marcada_en)
    cambia_veredicto = (p.conforme, p.observaciones) != (conforme, obs)
    primera = p.resultado is None
    p.resultado, p.conforme, p.observaciones = resultado.value, conforme, obs
    p.relevamiento_id, p.marcada_en = id_visita, momento
    if ruta.estado == EstadoRuta.PLANIFICADA.value:
        ruta.estado = EstadoRuta.EN_CURSO.value
    if p.habilitacion_id is not None:
        await _avanzar_habilitacion(
            session, actor, inspector, p, momento, veredicto=cambia_veredicto, primera=primera
        )
    if p.derivacion_id is not None and resultado is ResultadoParada.VISITADA:
        d = await session.get(DerivacionModel, p.derivacion_id, with_for_update=True)
        if d is not None and d.estado != "ANULADA":
            d.estado, d.inspeccionada_en = "INSPECCIONADA", momento
    _evento(
        session,
        actor,
        "habilitaciones.parada_marcada",
        "parada",
        str(p.id),
        {"ruta": str(ruta.id), "resultado": resultado.value, "conforme": conforme},
    )
    await session.commit()
    return p


def _momento(marcada_en: datetime | None) -> datetime:
    """La hora del celular (pudo estar sin señal), salvo que esté adelantada o sea absurda."""
    ahora = ahora_utc()
    if marcada_en is None or marcada_en.tzinfo is None:
        return ahora
    return marcada_en if ahora - timedelta(days=30) < marcada_en <= ahora else ahora


async def _avanzar_habilitacion(
    session: AsyncSession,
    actor: Actor,
    inspector: InspectorModel,
    p: ParadaModel,
    momento: datetime,
    *,
    veredicto: bool,
    primera: bool,
) -> None:
    h = await session.get(HabilitacionModel, p.habilitacion_id, with_for_update=True)
    # Si mientras tanto se otorgó la definitiva o se dio de baja, la visita queda igual en la ruta.
    if h is None or h.estado not in (
        EstadoHabilitacion.PROVISORIA.value,
        EstadoHabilitacion.CON_OBSERVACIONES.value,
    ):
        return
    if p.conforme is not None and veredicto:
        fecha = fecha_local(momento, get_settings().municipio_timezone)
        aplicar_inspeccion(
            session,
            actor,
            h,
            parametros(await configuracion(session)),
            fecha=max(fecha, h.provisoria_en),
            inspector=inspector.nombre,
            conforme=p.conforme,
            observaciones=p.observaciones,
        )
    elif p.conforme is None and primera and p.resultado == ResultadoParada.VISITADA.value:
        _historial(session, h, h.estado, "Se visitó el local, sin resultado.", inspector.nombre)


# --- Visitas -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RespuestaControl:
    item_id: uuid.UUID
    respuesta: Respuesta
    nota: str


@dataclass(frozen=True, slots=True)
class Firma:
    estado: FirmaEstado
    texto: str
    version: str
    nombre: str
    dni: str
    motivo: str
    firmado_en: datetime | None


@dataclass(frozen=True, slots=True)
class DatosVisita:
    clave: str
    padron_id: uuid.UUID | None
    fecha: datetime
    lat: float | None
    lon: float | None
    identidad: dict[str, str]
    domicilio: dict[str, str]
    control: Sequence[RespuestaControl]
    firma: Firma


async def _por_clave(session: AsyncSession, clave: str) -> RelevamientoModel | None:
    fila: RelevamientoModel | None = await session.scalar(
        select(RelevamientoModel).where(RelevamientoModel.clave == clave)
    )
    return fila


async def _visita_propia(
    session: AsyncSession, inspector: InspectorModel, clave: str
) -> RelevamientoModel:
    v = await _por_clave(session, clave)
    if v is None or v.inspector_id != inspector.id:
        raise NoExiste("Esa visita todavía no llegó.")
    return v


async def registrar_visita(
    session: AsyncSession, actor: Actor, d: DatosVisita
) -> RelevamientoModel:
    inspector = await exigir_inspector(session, actor)
    validar_clave(d.clave)
    ya = await _por_clave(session, d.clave)
    if ya is not None:
        return _mia(ya, inspector)
    if d.fecha.tzinfo is None or d.fecha > ahora_utc() + timedelta(hours=1):
        raise HabilitacionInvalida("La fecha de la visita no es válida. Revisá la del celular.")
    cfg = await configuracion(session)
    validar_firma(
        d.firma.estado, d.firma.texto, bool(cfg.descargo_oficina and cfg.descargo_contacto)
    )
    # El texto de cada control queda en la visita: si mañana cambia, esta se sigue leyendo igual.
    textos = {i.id: i.texto for i in await items_control(session)}
    datos = {
        "identidad": d.identidad,
        "domicilio": d.domicilio,
        "control": [
            {
                "item_id": str(r.item_id),
                "texto": textos.get(r.item_id, ""),
                "respuesta": r.respuesta.value,
                "nota": limpiar_nota(r.nota),
            }
            for r in d.control
        ],
    }
    if len(json.dumps(datos)) > MAX_DATOS + 400 * len(d.control):
        raise HabilitacionInvalida("La visita tiene demasiado texto.")
    comercio = await session.get(PadronModel, d.padron_id) if d.padron_id else None
    firmada = d.firma.estado is FirmaEstado.FIRMADA
    v = RelevamientoModel(
        id=uuid.uuid4(),
        clave=d.clave,
        padron_id=comercio.id if comercio else None,
        inscripcion=comercio.inscripcion_visible if comercio else "",
        inspector_id=inspector.id,
        fecha_visita=d.fecha,
        lat=d.lat,
        lon=d.lon,
        datos=datos,
        firma_estado=d.firma.estado.value,
        firma_texto=d.firma.texto,
        firma_version=d.firma.version[:40],
        firmante_nombre=d.firma.nombre[:200] if firmada else "",
        firmante_dni=d.firma.dni[:20] if firmada else "",
        firma_motivo="" if firmada else d.firma.motivo[:1000],
        firmado_en=d.firma.firmado_en if firmada else None,
        recibido_en=ahora_utc(),
    )
    session.add(v)
    _evento(
        session,
        actor,
        "habilitaciones.visita",
        "relevamiento",
        str(v.id),
        {"padron": str(v.padron_id or ""), "firma": v.firma_estado},
    )
    id_inspector = inspector.id
    try:
        await session.commit()
    except IntegrityError:  # el mismo envío llegó dos veces a la vez
        await session.rollback()
        ganadora = await _por_clave(session, d.clave)
        if ganadora is None:
            raise
        if ganadora.inspector_id != id_inspector:
            raise Repetido("Esa visita ya la registró otra persona.") from None
        return ganadora
    return v


def _mia(v: RelevamientoModel, inspector: InspectorModel) -> RelevamientoModel:
    if v.inspector_id != inspector.id:
        raise Repetido("Esa visita ya la registró otra persona.")
    return v


async def agregar_foto(
    session: AsyncSession, actor: Actor, clave: str, tipo_foto: TipoFoto, contenido: bytes
) -> None:
    """Una por tipo. Si ya estaba, es un reintento: se responde bien y no se toca."""
    v = await _visita_propia(session, await exigir_inspector(session, actor), clave)
    tipo = validar_foto(contenido, FOTO_VISITA_MAX)
    ya = await session.scalar(
        select(FotoRelevamientoModel.id).where(
            FotoRelevamientoModel.relevamiento_id == v.id,
            FotoRelevamientoModel.tipo_foto == tipo_foto.value,
        )
    )
    if ya is not None:
        return
    session.add(
        FotoRelevamientoModel(
            id=uuid.uuid4(),
            relevamiento_id=v.id,
            tipo_foto=tipo_foto.value,
            tipo=tipo,
            contenido=contenido,
            recibida_en=ahora_utc(),
        )
    )
    _evento(
        session,
        actor,
        "habilitaciones.visita_foto",
        "relevamiento",
        str(v.id),
        {"tipo": tipo_foto.value},
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()


@dataclass(frozen=True, slots=True)
class Visita:
    visita: RelevamientoModel
    inspector: str
    fotos: list[str]


async def visita(session: AsyncSession, alcance: Alcance, id_visita: uuid.UUID) -> Visita:
    await exigir_ve(session, alcance)
    fila = (
        await session.execute(
            select(RelevamientoModel, InspectorModel.nombre)
            .join(InspectorModel, InspectorModel.id == RelevamientoModel.inspector_id)
            .where(RelevamientoModel.id == id_visita)
        )
    ).first()
    if fila is None:
        raise NoExiste("La visita no existe.")
    fotos = await session.scalars(
        select(FotoRelevamientoModel.tipo_foto)
        .where(FotoRelevamientoModel.relevamiento_id == id_visita)
        .order_by(FotoRelevamientoModel.tipo_foto)
    )
    return Visita(fila[0], fila[1], list(fotos))


async def foto_visita(
    session: AsyncSession, alcance: Alcance, id_visita: uuid.UUID, tipo_foto: TipoFoto
) -> FotoRelevamientoModel:
    await exigir_ve(session, alcance)
    f = await session.scalar(
        select(FotoRelevamientoModel)
        .where(
            FotoRelevamientoModel.relevamiento_id == id_visita,
            FotoRelevamientoModel.tipo_foto == tipo_foto.value,
        )
        .options(undefer(FotoRelevamientoModel.contenido))
    )
    if f is None:
        raise NoExiste("La foto no existe.")
    return f


async def visitas_de_habilitacion(
    session: AsyncSession, id_habilitacion: uuid.UUID
) -> list[tuple[ParadaModel, RutaModel, str]]:
    filas = await session.execute(
        select(ParadaModel, RutaModel, InspectorModel.nombre)
        .join(RutaModel, RutaModel.id == ParadaModel.ruta_id)
        .outerjoin(InspectorModel, InspectorModel.id == RutaModel.inspector_id)
        .where(ParadaModel.habilitacion_id == id_habilitacion)
        .order_by(RutaModel.fecha.desc())
    )
    return [(p, r, n or "") for p, r, n in filas]
