"""Casos de uso de Habilitaciones (traído de suite-tarjeta). El callejero, el padrón, las rutas y
el inspector están en sus propios archivos de esta carpeta.

La solicitud entra por el formulario público (o la carga el municipio), Comercio la revisa y,
aprobada, emite la provisoria; después registra la inspección, otorga la definitiva y registra el
decreto. Cualquiera verifica una habilitación con el código del certificado.

Acceso por oficina, como Flota: la oficina de Comercio y los administradores operan; las oficinas
de consulta solo miran; las oficinas las elige un administrador. Los correos al titular se arman
acá y se mandan DESPUÉS del commit: si el correo falla, el trámite igual queda registrado.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, undefer

from municipal.config import Settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.infrastructure.models import OficinaModel
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.gasto.infrastructure.models import DecretoModel as DecretoGastoModel
from municipal.modules.habilitaciones.domain import callejero as dominio_calles
from municipal.modules.habilitaciones.domain.reglas import (
    ESTADOS_ABIERTOS,
    ETIQUETA_HABILITACION,
    ETIQUETA_SOLICITUD,
    REQUIEREN_MOTIVO,
    Alerta,
    DatoInvalido,
    DatosSolicitud,
    EstadoHabilitacion,
    EstadoSolicitud,
    HabilitacionInvalida,
    Parametros,
    alerta,
    domicilio,
    estado_efectivo,
    exigir_paso_solicitud,
    fecha_limite_subsanar,
    generar_codigo,
    nombre_archivo,
    nombre_comercio,
    puede_definitiva,
    puede_prorrogar,
    texto_decreto,
    tipo_por_contenido,
    validar_parametros,
    validar_plantilla,
    validar_solicitud,
    vencimiento_definitiva,
    vencimiento_prorroga,
    vencimiento_provisoria,
    vigente,
)
from municipal.modules.habilitaciones.domain.texto import normalizar
from municipal.modules.habilitaciones.infrastructure.models import (
    ArchivoSolicitudModel,
    CalleModel,
    ConfiguracionModel,
    CorrelativoModel,
    DecretoModel,
    DocumentoRequeridoModel,
    HabilitacionModel,
    HistorialHabilitacionModel,
    HistorialSolicitudModel,
    InspeccionModel,
    RequisitoModel,
    RubroModel,
    SolicitudModel,
)
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.shared.domain.tiempo import ahora_utc
from municipal.shared.infrastructure.correo import Mensaje

ACTOR_PORTAL = "portal-habilitaciones"
POR_TITULAR = "El titular (formulario público)"
MAX_ARCHIVOS = 20


def hoy() -> date:
    return _hoy()


class NoExiste(LookupError):
    pass


class Repetido(ValueError):
    pass


class SinPermiso(PermissionError):
    pass


class EnlaceInvalido(LookupError):
    """El enlace de seguimiento no existe o venció."""


SIN_VER = (
    "Habilitaciones la consultan la oficina de Comercio, las oficinas habilitadas para "
    "consultarla y los administradores."
)
SIN_OPERAR = "Esto lo hace un integrante de la oficina de Comercio o un administrador."


# --- Configuración y acceso --------------------------------------------------------------------


async def configuracion(session: AsyncSession) -> ConfiguracionModel:
    fila = await session.get(ConfiguracionModel, 1)
    if fila is None:  # la migración siembra la fila
        raise NoExiste("Falta la configuración de Habilitaciones.")
    return fila


def parametros(cfg: ConfiguracionModel) -> Parametros:
    return Parametros(
        provisoria_dias=cfg.provisoria_dias,
        permite_prorroga=cfg.permite_prorroga,
        prorroga_dias=cfg.prorroga_dias,
        max_prorrogas=cfg.max_prorrogas,
        al_vencer_caduca=cfg.al_vencer_caduca,
        inspeccion_obligatoria=cfg.inspeccion_obligatoria,
        dias_subsanar=cfg.dias_subsanar,
        definitiva_vence=cfg.definitiva_vence,
        definitiva_vigencia_dias=cfg.definitiva_vigencia_dias,
        aviso_previo_dias=cfg.aviso_previo_dias,
    )


@dataclass(frozen=True, slots=True)
class Acceso:
    config: ConfiguracionModel
    ve: bool
    opera: bool
    configura: bool  # administrador: elige las oficinas


async def acceso(session: AsyncSession, alcance: Alcance) -> Acceso:
    cfg = await configuracion(session)
    admin = alcance.actor.puede(Permiso.CONFIGURAR)
    opera = admin or bool(cfg.oficina_comercio and cfg.oficina_comercio in alcance.oficinas)
    ve = opera or bool(set(cfg.oficinas_consulta) & set(alcance.oficinas))
    return Acceso(cfg, ve, opera, admin)


async def exigir_ve(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermiso(SIN_VER)
    return a


async def exigir_opera(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.opera:
        raise SinPermiso(SIN_OPERAR)
    return a


def _config_dict(cfg: ConfiguracionModel) -> dict[str, Any]:
    return {
        "oficina_comercio": cfg.oficina_comercio,
        "oficinas_consulta": list(cfg.oficinas_consulta),
        **{
            k: getattr(cfg, k)
            for k in Parametros.__dataclass_fields__  # los plazos y reglas
        },
        "plantilla_version": cfg.plantilla_version,
        "firmante": cfg.firmante,
    }


async def actualizar_configuracion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    oficina_comercio: str,
    oficinas_consulta: Sequence[str],
    params: Parametros,
    plantilla_decreto: str,
    firmante: str,
) -> ConfiguracionModel:
    """Las oficinas las elige un administrador; los plazos y la plantilla, también Comercio."""
    a = await exigir_opera(session, alcance)
    cfg = a.config
    anterior = _config_dict(cfg)
    oficina = (oficina_comercio or "").strip()
    consulta = sorted({o.strip() for o in oficinas_consulta if o.strip()})
    if oficina != cfg.oficina_comercio or consulta != sorted(cfg.oficinas_consulta):
        if not a.configura:
            raise SinPermiso("Las oficinas de Habilitaciones las elige un administrador.")
        for codigo in ([oficina] if oficina else []) + consulta:
            of = await session.get(OficinaModel, codigo)
            if of is None or not of.activa:
                raise HabilitacionInvalida(f"La oficina {codigo} no existe o está inactiva.")
        cfg.oficina_comercio = oficina
        cfg.oficinas_consulta = consulta
    validar_parametros(params)
    for k in Parametros.__dataclass_fields__:
        setattr(cfg, k, getattr(params, k))
    plantilla = validar_plantilla(plantilla_decreto)
    if plantilla != cfg.plantilla_decreto:
        cfg.plantilla_decreto = plantilla
        cfg.plantilla_version += 1
    cfg.firmante = " ".join((firmante or "").split())[:200]
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "habilitaciones.configuracion",
        "configuracion",
        "1",
        {"anterior": anterior, "nueva": _config_dict(cfg)},
    )
    await session.commit()
    return cfg


# --- Listas: calles, rubros con requisitos, documentos -----------------------------------------


def _nombre(texto: str, maximo: int) -> str:
    limpio = " ".join((texto or "").split())
    if not limpio:
        raise HabilitacionInvalida("El nombre no puede quedar vacío.")
    if len(limpio) > maximo:
        raise HabilitacionInvalida(f"El nombre es demasiado largo (máximo {maximo} caracteres).")
    return limpio


async def _guardar(session: AsyncSession, mensaje: str) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(mensaje) from exc


async def calles(session: AsyncSession, solo_activas: bool = False) -> list[CalleModel]:
    consulta = select(CalleModel).order_by(func.lower(CalleModel.nombre), CalleModel.cardinal)
    if solo_activas:
        consulta = consulta.where(CalleModel.activa.is_(True))
    return list((await session.execute(consulta)).scalars())


def etiqueta_calle(c: CalleModel) -> str:
    return dominio_calles.etiqueta(c.nombre, c.cardinal)


def _calle_nueva(nombre: str, cardinal: str, activa: bool = True) -> CalleModel:
    return CalleModel(
        id=uuid.uuid4(),
        nombre=nombre,
        activa=activa,
        nombre_normalizado=dominio_calles.nombre_normalizado(nombre),
        tipo_via=dominio_calles.tipo_via(nombre),
        cardinal=cardinal,
        rango_aproximado=False,
        origen="MANUAL",
    )


async def guardar_calle(
    session: AsyncSession,
    alcance: Alcance,
    id_calle: uuid.UUID | None,
    nombre: str,
    activa: bool,
    cardinal: str | None = None,
) -> CalleModel:
    """Sin ``cardinal`` se conserva el que tenía la calle."""
    await exigir_opera(session, alcance)
    limpio = _nombre(nombre, 200)
    if cardinal is not None and cardinal not in dominio_calles.CARDINALES:
        raise HabilitacionInvalida("El cardinal es Norte, Sur, Este, Oeste o ninguno.")
    if id_calle is None:
        fila = _calle_nueva(limpio, cardinal or dominio_calles.CARDINALES[0], activa)
        session.add(fila)
    else:
        encontrada = await session.get(CalleModel, id_calle)
        if encontrada is None:
            raise NoExiste("La calle no existe.")
        fila = encontrada
        fila.nombre, fila.activa = limpio, activa
        fila.nombre_normalizado = dominio_calles.nombre_normalizado(limpio)
        fila.tipo_via = dominio_calles.tipo_via(limpio)
        fila.cardinal = cardinal or fila.cardinal
    _evento(
        session,
        alcance.actor,
        "habilitaciones.calle",
        "calle",
        str(fila.id),
        {"nombre": limpio, "cardinal": fila.cardinal, "activa": activa},
    )
    await _guardar(session, f"La calle «{limpio}» ya está en la lista.")
    return fila


async def importar_calles(session: AsyncSession, alcance: Alcance, texto: str) -> tuple[int, int]:
    """Agrega las calles pegadas (una por renglón). Devuelve (agregadas, ya estaban)."""
    await exigir_opera(session, alcance)
    existentes = {c.nombre.lower() for c in await calles(session)}
    nuevas: list[str] = []
    for renglon in (texto or "").splitlines():
        limpio = " ".join(renglon.split())
        if not limpio:
            continue
        if len(limpio) > 200:
            raise HabilitacionInvalida(f"Renglón demasiado largo: «{limpio[:40]}…».")
        if limpio.lower() in existentes:
            continue
        existentes.add(limpio.lower())
        nuevas.append(limpio)
    if len(nuevas) > 5000:
        raise HabilitacionInvalida("Pegá hasta 5.000 calles por vez.")
    total = len([r for r in (texto or "").splitlines() if r.strip()])
    for n in nuevas:
        session.add(_calle_nueva(n, dominio_calles.CARDINALES[0]))
    if nuevas:
        _evento(
            session,
            alcance.actor,
            "habilitaciones.calles_importadas",
            "calle",
            "lista",
            {"agregadas": len(nuevas)},
        )
    await _guardar(session, "Alguna calle ya estaba en la lista. Probá de nuevo.")
    return len(nuevas), total - len(nuevas)


@dataclass(frozen=True, slots=True)
class Rubro:
    rubro: RubroModel
    requisitos: list[RequisitoModel]


async def rubros(session: AsyncSession, solo_activos: bool = False) -> list[Rubro]:
    consulta = select(RubroModel).order_by(func.lower(RubroModel.nombre))
    if solo_activos:
        consulta = consulta.where(RubroModel.activo.is_(True))
    filas = list((await session.execute(consulta)).scalars())
    reqs = select(RequisitoModel).order_by(func.lower(RequisitoModel.texto))
    if solo_activos:
        reqs = reqs.where(RequisitoModel.activo.is_(True))
    por_rubro: dict[uuid.UUID, list[RequisitoModel]] = {}
    for r in (await session.execute(reqs)).scalars():
        por_rubro.setdefault(r.rubro_id, []).append(r)
    return [Rubro(f, por_rubro.get(f.id, [])) for f in filas]


async def rubros_para_elegir(session: AsyncSession) -> list[Rubro]:
    """Los activos, una sola vez cada uno: «Ferretería» y «ferreteria» son el mismo. Los guardados
    no se tocan. Queda el que tiene requisitos y, si no, el mejor escrito."""
    unicos: dict[str, Rubro] = {}
    for r in await rubros(session, solo_activos=True):
        clave = normalizar(r.rubro.nombre)
        otro = unicos.get(clave)
        if otro is None or _cuan_bien_escrito(r) > _cuan_bien_escrito(otro):
            unicos[clave] = r
    return sorted(unicos.values(), key=lambda r: normalizar(r.rubro.nombre))


def _cuan_bien_escrito(r: Rubro) -> tuple[bool, bool, bool, bool]:
    nombre = r.rubro.nombre
    return (bool(r.requisitos), not nombre.isupper(), nombre[:1].isupper(), not nombre.isascii())


async def guardar_rubro(
    session: AsyncSession, alcance: Alcance, id_rubro: uuid.UUID | None, nombre: str, activo: bool
) -> RubroModel:
    await exigir_opera(session, alcance)
    limpio = _nombre(nombre, 120)
    if id_rubro is None:
        fila = RubroModel(id=uuid.uuid4(), nombre=limpio, activo=activo)
        session.add(fila)
    else:
        encontrado = await session.get(RubroModel, id_rubro)
        if encontrado is None:
            raise NoExiste("El rubro no existe.")
        fila = encontrado
        fila.nombre, fila.activo = limpio, activo
    _evento(
        session,
        alcance.actor,
        "habilitaciones.rubro",
        "rubro",
        str(fila.id),
        {"nombre": limpio, "activo": activo},
    )
    await _guardar(session, f"El rubro «{limpio}» ya está en la lista.")
    return fila


async def guardar_requisito(
    session: AsyncSession,
    alcance: Alcance,
    id_requisito: uuid.UUID | None,
    *,
    rubro_id: uuid.UUID,
    texto: str,
    activo: bool,
) -> RequisitoModel:
    await exigir_opera(session, alcance)
    if await session.get(RubroModel, rubro_id) is None:
        raise NoExiste("El rubro no existe.")
    limpio = _nombre(texto, 300)
    if id_requisito is None:
        fila = RequisitoModel(id=uuid.uuid4(), rubro_id=rubro_id, texto=limpio, activo=activo)
        session.add(fila)
    else:
        encontrado = await session.get(RequisitoModel, id_requisito)
        if encontrado is None or encontrado.rubro_id != rubro_id:
            raise NoExiste("El requisito no existe.")
        fila = encontrado
        fila.texto, fila.activo = limpio, activo
    _evento(
        session,
        alcance.actor,
        "habilitaciones.requisito",
        "requisito",
        str(fila.id),
        {"rubro": str(rubro_id), "texto": limpio, "activo": activo},
    )
    await session.commit()
    return fila


async def documentos(
    session: AsyncSession, solo_activos: bool = False
) -> list[DocumentoRequeridoModel]:
    consulta = select(DocumentoRequeridoModel).order_by(
        DocumentoRequeridoModel.orden, func.lower(DocumentoRequeridoModel.nombre)
    )
    if solo_activos:
        consulta = consulta.where(DocumentoRequeridoModel.activo.is_(True))
    return list((await session.execute(consulta)).scalars())


async def guardar_documento(
    session: AsyncSession,
    alcance: Alcance,
    id_documento: uuid.UUID | None,
    *,
    nombre: str,
    descripcion: str,
    obligatorio: bool,
    activo: bool,
    orden: int,
) -> DocumentoRequeridoModel:
    await exigir_opera(session, alcance)
    limpio = _nombre(nombre, 200)
    desc = " ".join((descripcion or "").split())[:300]
    if not 0 <= orden <= 999:
        raise HabilitacionInvalida("El orden va de 0 a 999.")
    if id_documento is None:
        fila = DocumentoRequeridoModel(
            id=uuid.uuid4(),
            nombre=limpio,
            descripcion=desc,
            obligatorio=obligatorio,
            activo=activo,
            orden=orden,
        )
        session.add(fila)
    else:
        encontrado = await session.get(DocumentoRequeridoModel, id_documento)
        if encontrado is None:
            raise NoExiste("El papel no existe.")
        fila = encontrado
        fila.nombre, fila.descripcion = limpio, desc
        fila.obligatorio, fila.activo, fila.orden = obligatorio, activo, orden
    _evento(
        session,
        alcance.actor,
        "habilitaciones.documento",
        "documento_requerido",
        str(fila.id),
        {"nombre": limpio, "obligatorio": obligatorio, "activo": activo},
    )
    await _guardar(session, f"El papel «{limpio}» ya está en la lista.")
    return fila


# --- Solicitud: archivos y validación contra la configuración -----------------------------------


@dataclass(frozen=True, slots=True)
class ArchivoRecibido:
    documento_id: uuid.UUID
    nombre_archivo: str
    contenido: bytes


@dataclass(frozen=True, slots=True)
class _Adjunto:
    documento: DocumentoRequeridoModel
    nombre_archivo: str
    tipo: str
    contenido: bytes


async def _validar_listas(session: AsyncSession, d: DatosSolicitud) -> None:
    lista_calles = await calles(session, solo_activas=True)
    if lista_calles and d.calle.lower() not in {etiqueta_calle(c).lower() for c in lista_calles}:
        raise DatoInvalido("calle", "Elegí la calle de la lista.")
    activos = {r.rubro.nombre.lower() for r in await rubros(session, solo_activos=True)}
    if activos and d.rubro.lower() not in activos:
        raise DatoInvalido("rubro", "Elegí el rubro de la lista.")


async def _validar_archivos(
    session: AsyncSession,
    cfg: Settings,
    recibidos: Sequence[ArchivoRecibido],
    ya_presentados: set[uuid.UUID],
    exigir_obligatorios: bool,
) -> list[_Adjunto]:
    docs = {d.id: d for d in await documentos(session, solo_activos=True)}
    maximo = cfg.habilitaciones_archivo_max_mb * 1024 * 1024
    if len(recibidos) > MAX_ARCHIVOS:
        raise HabilitacionInvalida(f"Adjuntá hasta {MAX_ARCHIVOS} archivos.")
    salida: list[_Adjunto] = []
    vistos: set[uuid.UUID] = set()
    for r in recibidos:
        doc = docs.get(r.documento_id)
        if doc is None:
            raise DatoInvalido(
                f"documento:{r.documento_id}",
                "Uno de los papeles ya no se pide: recargá la página.",
            )
        campo = f"documento:{doc.id}"
        if doc.id in vistos:
            raise DatoInvalido(campo, f"{doc.nombre}: adjuntá un solo archivo.")
        vistos.add(doc.id)
        if not r.contenido:
            raise DatoInvalido(campo, f"{doc.nombre}: el archivo está vacío.")
        if len(r.contenido) > maximo:
            raise DatoInvalido(
                campo, f"{doc.nombre}: el archivo supera {cfg.habilitaciones_archivo_max_mb} MB."
            )
        tipo = tipo_por_contenido(r.contenido)
        if tipo is None:
            raise DatoInvalido(
                campo, f"{doc.nombre}: solo se aceptan fotos (JPG, PNG, WebP) o PDF."
            )
        salida.append(_Adjunto(doc, nombre_archivo(r.nombre_archivo), tipo, r.contenido))
    if exigir_obligatorios:
        for doc in docs.values():
            if doc.obligatorio and doc.id not in vistos and doc.id not in ya_presentados:
                raise DatoInvalido(f"documento:{doc.id}", f"{doc.nombre}: adjuntá este papel.")
    return salida


async def _guardar_archivos(
    session: AsyncSession,
    solicitud_id: uuid.UUID,
    adjuntos: Sequence[_Adjunto],
    momento: datetime,
    por: str,
) -> None:
    if adjuntos:
        # El archivo anterior del mismo papel queda como historial (no vigente).
        await session.execute(
            update(ArchivoSolicitudModel)
            .where(
                ArchivoSolicitudModel.solicitud_id == solicitud_id,
                ArchivoSolicitudModel.documento_id.in_([a.documento.id for a in adjuntos]),
                ArchivoSolicitudModel.vigente.is_(True),
            )
            .values(vigente=False)
        )
    for a in adjuntos:
        session.add(
            ArchivoSolicitudModel(
                id=uuid.uuid4(),
                solicitud_id=solicitud_id,
                documento_id=a.documento.id,
                nombre_documento=a.documento.nombre,
                nombre_archivo=a.nombre_archivo,
                tipo=a.tipo,
                tamano=len(a.contenido),
                contenido=a.contenido,
                vigente=True,
                subido_en=momento,
                subido_por=por,
            )
        )


def _con_unificadas(solicitud_id: uuid.UUID) -> Select[tuple[uuid.UUID]]:
    """La solicitud y las repetidas que se le unificaron."""
    return select(SolicitudModel.id).where(
        or_(SolicitudModel.id == solicitud_id, SolicitudModel.unificada_en_id == solicitud_id)
    )


async def archivos_vigentes(
    session: AsyncSession, solicitud_id: uuid.UUID
) -> list[ArchivoSolicitudModel]:
    """Los de la solicitud y los de sus repetidas unificadas."""
    return list(
        (
            await session.execute(
                select(ArchivoSolicitudModel)
                .where(
                    ArchivoSolicitudModel.solicitud_id.in_(_con_unificadas(solicitud_id)),
                    ArchivoSolicitudModel.vigente.is_(True),
                )
                .order_by(ArchivoSolicitudModel.subido_en, ArchivoSolicitudModel.nombre_documento)
            )
        ).scalars()
    )


# --- Enlace de seguimiento y correos -----------------------------------------------------------


def huella(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _nuevo_enlace(fila: SolicitudModel, cfg: Settings, momento: datetime) -> str:
    token = secrets.token_urlsafe(32)
    fila.enlace_hash = huella(token)
    fila.enlace_vence_en = momento + timedelta(days=cfg.habilitaciones_enlace_dias)
    return f"{cfg.web_url.rstrip('/')}/habilitacion/seguimiento/{token}"


def numero_solicitud(s: SolicitudModel) -> str:
    return f"{s.numero}/{s.anio}"


def _correo(s: SolicitudModel, cfg: Settings, cuerpo: str, enlace: str | None) -> Mensaje:
    nombre = nombre_comercio(s.razon_social, s.nombre_fantasia)
    texto = f"Hola, {s.titular_nombre}.\n\n{cuerpo}"
    if enlace:
        texto += (
            f"\n\nPodés ver el trámite y adjuntar lo que falte en este enlace:\n{enlace}\n\n"
            f"El enlace es personal y vence a los {cfg.habilitaciones_enlace_dias} días. "
            "No lo compartas."
        )
    texto += "\n\nEste correo se envió automáticamente; no lo respondas."
    return Mensaje(
        s.email, f"Habilitación comercial de {nombre}: solicitud {numero_solicitud(s)}", texto
    )


@dataclass(slots=True)
class Resultado[T]:
    valor: T
    mensajes: list[Mensaje] = field(default_factory=list)


async def _siguiente_numero(session: AsyncSession, anio: int) -> int:
    await session.execute(
        insert(CorrelativoModel).values(anio=anio, ultimo=0).on_conflict_do_nothing()
    )
    fila = await session.get(CorrelativoModel, anio, with_for_update=True, populate_existing=True)
    assert fila is not None
    fila.ultimo += 1
    return fila.ultimo


def _historial_solicitud(
    session: AsyncSession, s: SolicitudModel, anterior: str, detalle: str, por: str
) -> None:
    session.add(
        HistorialSolicitudModel(
            id=uuid.uuid4(),
            solicitud_id=s.id,
            estado_anterior=anterior,
            estado_nuevo=s.estado,
            detalle=detalle[:4000],
            por=por,
            fecha=ahora_utc(),
        )
    )


def _auditables(d: DatosSolicitud) -> dict[str, str]:
    # DNI, teléfono y correo no van a la auditoría: ya están en la fila de la solicitud.
    return {
        "razon_social": d.razon_social,
        "nombre_fantasia": d.nombre_fantasia,
        "calle": d.calle,
        "numero": d.numero,
        "rubro": d.rubro,
    }


async def crear_solicitud(
    session: AsyncSession,
    cfg: Settings,
    datos: DatosSolicitud,
    recibidos: Sequence[ArchivoRecibido],
    *,
    origen: str,
    por: str,
    exigir_obligatorios: bool,
    exigir_listas: bool = True,
) -> tuple[SolicitudModel, str]:
    d = validar_solicitud(datos)
    if exigir_listas:
        await _validar_listas(session, d)
    adjuntos = await _validar_archivos(session, cfg, recibidos, set(), exigir_obligatorios)
    momento = ahora_utc()
    anio = _hoy().year
    s = SolicitudModel(
        id=uuid.uuid4(),
        anio=anio,
        numero=await _siguiente_numero(session, anio),
        estado=EstadoSolicitud.RECIBIDA.value,
        origen=origen,
        titular_nombre=d.titular_nombre,
        titular_apellido=d.titular_apellido,
        dni=d.dni,
        razon_social=d.razon_social,
        nombre_fantasia=d.nombre_fantasia,
        calle=d.calle,
        numero_puerta=d.numero,
        nomenclatura_catastral=d.nomenclatura_catastral,
        rubro=d.rubro,
        telefono=d.telefono,
        email=d.email,
        motivo="",
        tomada_por="",
        tomada_en=None,
        presentada_en=momento,
        actualizado_en=momento,
    )
    enlace = _nuevo_enlace(s, cfg, momento)
    session.add(s)
    await session.flush()
    await _guardar_archivos(session, s.id, adjuntos, momento, por)
    _historial_solicitud(
        session,
        s,
        "",
        "Ingresó por el formulario público." if origen == "WEB" else "La cargó el municipio.",
        por,
    )
    return s, enlace


async def presentar(
    session: AsyncSession,
    cfg: Settings,
    datos: DatosSolicitud,
    recibidos: Sequence[ArchivoRecibido],
) -> Resultado[SolicitudModel]:
    """Formulario público: la solicitud entra «recibida» y el titular recibe el enlace."""
    s, enlace = await crear_solicitud(
        session, cfg, datos, recibidos, origen="WEB", por=POR_TITULAR, exigir_obligatorios=True
    )
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=ACTOR_PORTAL,
            accion="habilitaciones.solicitud_presentada",
            entidad="solicitud",
            entidad_id=str(s.id),
            datos=_auditables(validar_solicitud(datos)),
        ),
    )
    await session.commit()
    cuerpo = (
        f"Recibimos la solicitud de habilitación comercial n.º {numero_solicitud(s)}. "
        "La vamos a revisar y te avisamos por este medio."
    )
    return Resultado(s, [_correo(s, cfg, cuerpo, enlace)])


async def cargar_manual(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    datos: DatosSolicitud,
    recibidos: Sequence[ArchivoRecibido],
) -> Resultado[SolicitudModel]:
    """Una solicitud que entró por otra vía (en papel, por correo) la carga Comercio. Los papeles
    obligatorios no se exigen: se pueden pedir después con «Falta documentación»."""
    await exigir_opera(session, alcance)
    s, enlace = await crear_solicitud(
        session,
        cfg,
        datos,
        recibidos,
        origen="MANUAL",
        por=_firma(alcance.actor),
        exigir_obligatorios=False,
    )
    _evento(
        session,
        alcance.actor,
        "habilitaciones.solicitud_cargada",
        "solicitud",
        str(s.id),
        _auditables(validar_solicitud(datos)),
    )
    await session.commit()
    cuerpo = (
        f"El municipio registró tu solicitud de habilitación comercial n.º {numero_solicitud(s)}. "
        "La vamos a revisar y te avisamos por este medio."
    )
    return Resultado(s, [_correo(s, cfg, cuerpo, enlace)])


async def por_enlace(
    session: AsyncSession, token: str, para_modificar: bool = False
) -> SolicitudModel:
    """Por el enlace del correo o por el código SOL-… que anotó la persona. El de una repetida
    abre la solicitud en la que se unificó."""
    buscada, momento = huella(token), ahora_utc()
    consulta = select(SolicitudModel).where(
        or_(
            and_(SolicitudModel.enlace_hash == buscada, SolicitudModel.enlace_vence_en > momento),
            and_(SolicitudModel.codigo_hash == buscada, SolicitudModel.codigo_vence_en > momento),
        )
    )
    if para_modificar:
        consulta = consulta.with_for_update()
    fila = (await session.execute(consulta)).scalar_one_or_none()
    if fila is None:
        raise EnlaceInvalido()
    if fila.unificada_en_id is not None:
        queda = await session.get(
            SolicitudModel,
            fila.unificada_en_id,
            with_for_update=para_modificar,
            populate_existing=True,
        )
        assert queda is not None  # lo asegura la clave foránea
        return queda
    return fila


async def completar(
    session: AsyncSession, cfg: Settings, token: str, recibidos: Sequence[ArchivoRecibido]
) -> SolicitudModel:
    return await _completar(
        session, cfg, await por_enlace(session, token, para_modificar=True), recibidos
    )


def _es_su_correo(correo: str) -> ColumnElement[bool]:
    """El correo de la cuenta llega en minúsculas; el de una solicitud traída, como se escribió."""
    return func.lower(func.btrim(SolicitudModel.email)) == correo


async def de_la_cuenta(session: AsyncSession, correo: str) -> list[SolicitudModel]:
    """Las solicitudes hechas con el correo que esa cuenta del portal tiene confirmado.

    De las unificadas muestra solo la que quedó, si también es de esa cuenta."""
    suyas = select(SolicitudModel.id).where(_es_su_correo(correo))
    filas = await session.scalars(
        select(SolicitudModel)
        .where(
            _es_su_correo(correo),
            or_(
                SolicitudModel.unificada_en_id.is_(None),
                SolicitudModel.unificada_en_id.not_in(suyas),
            ),
        )
        .order_by(SolicitudModel.presentada_en.desc())
        .limit(100)
    )
    return list(filas)


async def una_de_la_cuenta(
    session: AsyncSession, correo: str, id_: uuid.UUID, para_modificar: bool = False
) -> SolicitudModel:
    consulta = select(SolicitudModel).where(SolicitudModel.id == id_, _es_su_correo(correo))
    if para_modificar:
        consulta = consulta.with_for_update()
    s = (await session.execute(consulta)).scalar_one_or_none()
    if s is None:
        raise NoExiste("No encontramos esa solicitud en tu cuenta.")
    return s


async def completar_desde_cuenta(
    session: AsyncSession,
    cfg: Settings,
    correo: str,
    id_: uuid.UUID,
    recibidos: Sequence[ArchivoRecibido],
) -> SolicitudModel:
    s = await una_de_la_cuenta(session, correo, id_, para_modificar=True)
    return await _completar(session, cfg, s, recibidos)


async def _completar(
    session: AsyncSession, cfg: Settings, s: SolicitudModel, recibidos: Sequence[ArchivoRecibido]
) -> SolicitudModel:
    """El titular adjunta lo que le pidieron; la solicitud vuelve a revisión."""
    if s.estado != EstadoSolicitud.FALTA_DOCUMENTACION.value:
        raise HabilitacionInvalida("Tu solicitud no tiene papeles pendientes.")
    if not recibidos:
        raise HabilitacionInvalida("Adjuntá al menos un archivo.")
    vigentes = {a.documento_id for a in await archivos_vigentes(session, s.id) if a.documento_id}
    adjuntos = await _validar_archivos(session, cfg, recibidos, vigentes, exigir_obligatorios=True)
    momento = ahora_utc()
    await _guardar_archivos(session, s.id, adjuntos, momento, POR_TITULAR)
    anterior = s.estado
    s.estado = EstadoSolicitud.EN_REVISION.value
    s.actualizado_en = momento
    _historial_solicitud(
        session,
        s,
        anterior,
        "El titular adjuntó: " + ", ".join(a.documento.nombre for a in adjuntos) + ".",
        POR_TITULAR,
    )
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=momento,
            actor_id=ACTOR_PORTAL,
            accion="habilitaciones.solicitud_completada",
            entidad="solicitud",
            entidad_id=str(s.id),
            datos={"papeles": [str(a.documento.id) for a in adjuntos]},
        ),
    )
    await session.commit()
    return s


async def agregar_papel(
    session: AsyncSession, cfg: Settings, s: SolicitudModel, recibido: ArchivoRecibido
) -> str:
    """Un papel suelto, en cualquier momento del trámite. Si faltaba documentación y ya están todos
    los obligatorios, la solicitud vuelve a revisión. Devuelve el nombre con que quedó."""
    momento = ahora_utc()
    adjuntos = await _validar_archivos(session, cfg, [recibido], set(), exigir_obligatorios=False)
    await _guardar_archivos(session, s.id, adjuntos, momento, POR_TITULAR)
    await session.flush()
    anterior = s.estado
    s.actualizado_en = momento
    if s.estado == EstadoSolicitud.FALTA_DOCUMENTACION.value:
        tiene = {a.documento_id for a in await archivos_vigentes(session, s.id)}
        pedidos = await documentos(session, solo_activos=True)
        if all(d.id in tiene for d in pedidos if d.obligatorio):
            s.estado = EstadoSolicitud.EN_REVISION.value
    _historial_solicitud(
        session, s, anterior, f"El titular adjuntó: {adjuntos[0].documento.nombre}.", POR_TITULAR
    )
    return adjuntos[0].nombre_archivo


# --- Solicitud: bandeja y revisión -------------------------------------------------------------


async def listar_solicitudes(
    session: AsyncSession,
    alcance: Alcance,
    *,
    estado: EstadoSolicitud | None,
    q: str,
    mias: bool = False,
) -> list[SolicitudModel]:
    await exigir_ve(session, alcance)
    consulta = select(SolicitudModel).order_by(SolicitudModel.presentada_en.desc()).limit(500)
    if estado is not None or not q.strip():
        # Las repetidas ya unificadas solo salen si se las busca.
        consulta = consulta.where(SolicitudModel.unificada_en_id.is_(None))
    if estado is not None:
        consulta = consulta.where(SolicitudModel.estado == estado.value)
    if mias:
        consulta = consulta.where(SolicitudModel.tomada_por == _firma(alcance.actor))
    texto = " ".join((q or "").split())
    if texto:
        patron = f"%{texto}%"
        condiciones: list[ColumnElement[bool]] = [
            SolicitudModel.razon_social.ilike(patron),
            SolicitudModel.nombre_fantasia.ilike(patron),
            SolicitudModel.titular_apellido.ilike(patron),
            SolicitudModel.calle.ilike(patron),
        ]
        partes = texto.split("/")
        if partes[0].isdigit() and len(partes[0]) < 10:
            condiciones.append(SolicitudModel.numero == int(partes[0]))
        documento = "".join(c for c in texto if c.isdigit())
        if len(documento) >= 6 and not any(c.isalpha() for c in texto):
            condiciones.append(SolicitudModel.dni == documento)
        consulta = consulta.where(or_(*condiciones))
    return list((await session.execute(consulta)).scalars())


async def posibles_repetidas(
    session: AsyncSession, filas: Sequence[SolicitudModel]
) -> set[uuid.UUID]:
    """De ``filas``, las abiertas que comparten DNI y domicilio con otra abierta."""
    otra = aliased(SolicitudModel)
    abiertos = [e.value for e in ESTADOS_ABIERTOS]
    return set(
        await session.scalars(
            select(SolicitudModel.id)
            .join(
                otra,
                and_(
                    otra.id != SolicitudModel.id,
                    otra.dni == SolicitudModel.dni,
                    func.lower(otra.calle) == func.lower(SolicitudModel.calle),
                    otra.numero_puerta == SolicitudModel.numero_puerta,
                ),
            )
            .where(
                SolicitudModel.id.in_([s.id for s in filas]),
                SolicitudModel.dni != "",
                *(
                    x
                    for t in (SolicitudModel, otra)
                    for x in (t.estado.in_(abiertos), t.unificada_en_id.is_(None))
                ),
            )
        )
    )


@dataclass(frozen=True, slots=True)
class FichaSolicitud:
    solicitud: SolicitudModel
    archivos: list[ArchivoSolicitudModel]
    historial: list[HistorialSolicitudModel]
    habilitacion: HabilitacionModel | None
    requisitos_rubro: list[str]


async def requisitos_de(session: AsyncSession, rubro: str) -> list[str]:
    filas = await session.execute(
        select(RequisitoModel.texto)
        .join(RubroModel, RubroModel.id == RequisitoModel.rubro_id)
        .where(func.lower(RubroModel.nombre) == rubro.lower(), RequisitoModel.activo.is_(True))
        .order_by(func.lower(RequisitoModel.texto))
    )
    return list(filas.scalars())


async def _solicitud(session: AsyncSession, id_solicitud: uuid.UUID) -> SolicitudModel:
    s = await session.get(SolicitudModel, id_solicitud)
    if s is None:
        raise NoExiste("La solicitud no existe.")
    return s


def _exigir_no_unificada(s: SolicitudModel) -> None:
    if s.unificada_en_id is not None:
        raise HabilitacionInvalida(
            "Esta solicitud está unificada en otra: el trámite sigue en esa."
        )


async def ficha_solicitud(
    session: AsyncSession, alcance: Alcance, id_solicitud: uuid.UUID
) -> FichaSolicitud:
    await exigir_ve(session, alcance)
    s = await _solicitud(session, id_solicitud)
    historial = (
        await session.execute(
            select(HistorialSolicitudModel)
            .where(HistorialSolicitudModel.solicitud_id.in_(_con_unificadas(s.id)))
            .order_by(HistorialSolicitudModel.fecha)
        )
    ).scalars()
    hab = (
        await session.execute(
            select(HabilitacionModel).where(HabilitacionModel.solicitud_id == s.id)
        )
    ).scalar_one_or_none()
    return FichaSolicitud(
        s,
        await archivos_vigentes(session, s.id),
        list(historial),
        hab,
        await requisitos_de(session, s.rubro),
    )


async def archivo(
    session: AsyncSession, alcance: Alcance, id_archivo: uuid.UUID
) -> ArchivoSolicitudModel:
    await exigir_ve(session, alcance)
    a = await session.get(
        ArchivoSolicitudModel, id_archivo, options=[undefer(ArchivoSolicitudModel.contenido)]
    )
    if a is None:
        raise NoExiste("El archivo no existe.")
    return a


async def tomar(session: AsyncSession, alcance: Alcance, id_solicitud: uuid.UUID) -> SolicitudModel:
    """Una persona la toma y queda a la vista (evita que dos revisen lo mismo)."""
    await exigir_opera(session, alcance)
    s = await _solicitud(session, id_solicitud)
    _exigir_no_unificada(s)
    s.tomada_por = _firma(alcance.actor)
    s.tomada_en = ahora_utc()
    _evento(session, alcance.actor, "habilitaciones.solicitud_tomada", "solicitud", str(s.id), {})
    await session.commit()
    return s


async def cambiar_estado_solicitud(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    id_solicitud: uuid.UUID,
    nuevo: EstadoSolicitud,
    motivo: str,
) -> Resultado[SolicitudModel]:
    await exigir_opera(session, alcance)
    s = await _solicitud(session, id_solicitud)
    _exigir_no_unificada(s)
    anterior = EstadoSolicitud(s.estado)
    exigir_paso_solicitud(anterior, nuevo)
    texto = (motivo or "").strip()[:4000]
    if nuevo in REQUIEREN_MOTIVO and len(texto) < 5:
        raise HabilitacionInvalida(
            "Escribí qué falta o por qué se rechaza: es lo que lee el titular."
        )
    momento = ahora_utc()
    s.estado = nuevo.value
    s.motivo = texto if nuevo in REQUIEREN_MOTIVO else ""
    s.actualizado_en = momento
    enlace = None
    if nuevo is EstadoSolicitud.FALTA_DOCUMENTACION:
        enlace = _nuevo_enlace(s, cfg, momento)  # vuelve a vencer desde hoy
    _historial_solicitud(session, s, anterior.value, texto, _firma(alcance.actor))
    _evento(
        session,
        alcance.actor,
        "habilitaciones.solicitud_estado",
        "solicitud",
        str(s.id),
        {"anterior": anterior.value, "nuevo": nuevo.value, "motivo": texto},
    )
    await session.commit()
    mensajes: list[Mensaje] = []
    if nuevo is EstadoSolicitud.FALTA_DOCUMENTACION:
        mensajes.append(
            _correo(
                s, cfg, f"Para seguir con tu solicitud necesitamos lo siguiente:\n\n{texto}", enlace
            )
        )
    elif nuevo is EstadoSolicitud.RECHAZADA:
        mensajes.append(_correo(s, cfg, f"Tu solicitud fue rechazada. Motivo:\n\n{texto}", None))
    elif nuevo is EstadoSolicitud.APROBADA:
        mensajes.append(
            _correo(
                s,
                cfg,
                "Tu solicitud fue aprobada. Te avisamos cuando se emita la habilitación "
                "provisoria.",
                None,
            )
        )
    return Resultado(s, mensajes)


# --- Habilitación ------------------------------------------------------------------------------


def _historial(
    session: AsyncSession, h: HabilitacionModel, anterior: str, detalle: str, por: str
) -> None:
    session.add(
        HistorialHabilitacionModel(
            id=uuid.uuid4(),
            habilitacion_id=h.id,
            estado_anterior=anterior,
            estado_nuevo=h.estado,
            detalle=detalle[:4000],
            por=por,
            fecha=ahora_utc(),
        )
    )


async def _habilitacion(
    session: AsyncSession, id_habilitacion: uuid.UUID, bloquear: bool = False
) -> HabilitacionModel:
    h = await session.get(HabilitacionModel, id_habilitacion, with_for_update=bloquear)
    if h is None:
        raise NoExiste("La habilitación no existe.")
    return h


async def emitir_provisoria(
    session: AsyncSession, cfg: Settings, alcance: Alcance, id_solicitud: uuid.UUID
) -> Resultado[HabilitacionModel]:
    a = await exigir_opera(session, alcance)
    s = await session.get(SolicitudModel, id_solicitud, with_for_update=True)
    if s is None:
        raise NoExiste("La solicitud no existe.")
    if s.estado != EstadoSolicitud.APROBADA.value:
        raise HabilitacionInvalida("La provisoria se emite sobre una solicitud aprobada.")
    ya = (
        await session.execute(
            select(HabilitacionModel.id).where(HabilitacionModel.solicitud_id == s.id)
        )
    ).first()
    if ya is not None:
        raise Repetido("Esta solicitud ya tiene su habilitación.")
    p = parametros(a.config)
    dia = _hoy()
    h = HabilitacionModel(
        id=uuid.uuid4(),
        codigo=generar_codigo(),
        estado=EstadoHabilitacion.PROVISORIA.value,
        solicitud_id=s.id,
        nombre=nombre_comercio(s.razon_social, s.nombre_fantasia),
        rubro=s.rubro,
        domicilio=domicilio(s.calle, s.numero_puerta),
        padron_id=s.padron_id,
        provisoria_en=dia,
        definitiva_en=None,
        vence_el=vencimiento_provisoria(dia, p),
        prorrogas_usadas=0,
        observaciones="",
        subsanar_hasta=None,
        inspeccion_conforme=False,
        creada_en=ahora_utc(),
        actualizado_en=ahora_utc(),
    )
    session.add(h)
    await session.flush()
    assert h.vence_el is not None
    _historial(
        session,
        h,
        "",
        f"Provisoria emitida; vence el {h.vence_el:%d/%m/%Y}. Falta la inspección.",
        _firma(alcance.actor),
    )
    _evento(
        session,
        alcance.actor,
        "habilitaciones.provisoria",
        "habilitacion",
        str(h.id),
        {"solicitud": str(s.id), "vence": h.vence_el.isoformat(), "codigo": h.codigo},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Esa solicitud ya tiene su habilitación.") from exc
    cuerpo = (
        f"Se emitió la habilitación provisoria de «{h.nombre}». Podés trabajar hasta el "
        f"{h.vence_el:%d/%m/%Y} mientras se completa el trámite (falta la inspección del local)."
        f"\n\nCódigo de la habilitación: {h.codigo}"
    )
    return Resultado(h, [_correo(s, cfg, cuerpo, None)])


async def prorrogar(
    session: AsyncSession, alcance: Alcance, id_habilitacion: uuid.UUID, motivo: str
) -> HabilitacionModel:
    a = await exigir_opera(session, alcance)
    h = await _habilitacion(session, id_habilitacion, bloquear=True)
    p = parametros(a.config)
    dia = _hoy()
    impedimento = puede_prorrogar(
        EstadoHabilitacion(h.estado), h.prorrogas_usadas, h.vence_el, dia, p
    )
    if impedimento:
        raise HabilitacionInvalida(impedimento)
    texto = " ".join((motivo or "").split())[:1000]
    if len(texto) < 5:
        raise HabilitacionInvalida("Escribí el motivo de la prórroga.")
    anterior = h.vence_el
    h.vence_el = vencimiento_prorroga(h.vence_el, dia, p)
    h.prorrogas_usadas += 1
    h.actualizado_en = ahora_utc()
    _historial(
        session,
        h,
        h.estado,
        f"Prórroga {h.prorrogas_usadas}: vence el {h.vence_el:%d/%m/%Y}. Motivo: {texto}",
        _firma(alcance.actor),
    )
    _evento(
        session,
        alcance.actor,
        "habilitaciones.prorroga",
        "habilitacion",
        str(h.id),
        {
            "anterior": anterior.isoformat() if anterior else None,
            "nuevo": h.vence_el.isoformat(),
            "motivo": texto,
        },
    )
    await session.commit()
    return h


async def pedir_inspeccion(
    session: AsyncSession, alcance: Alcance, id_habilitacion: uuid.UUID
) -> HabilitacionModel:
    """La deja lista para sumarla a una ruta."""
    await exigir_opera(session, alcance)
    h = await _habilitacion(session, id_habilitacion, bloquear=True)
    _exigir_inspeccionable(h)
    if h.inspeccion_conforme:
        raise HabilitacionInvalida("La inspección ya está conforme.")
    if h.inspeccion_pedida_en is not None:
        return h
    h.inspeccion_pedida_en = h.actualizado_en = ahora_utc()
    _historial(session, h, h.estado, "Se pidió la inspección.", _firma(alcance.actor))
    _evento(
        session,
        alcance.actor,
        "habilitaciones.inspeccion_pedida",
        "habilitacion",
        str(h.id),
        {},
    )
    await session.commit()
    return h


def _exigir_inspeccionable(h: HabilitacionModel) -> None:
    if h.estado not in (
        EstadoHabilitacion.PROVISORIA.value,
        EstadoHabilitacion.CON_OBSERVACIONES.value,
    ):
        raise HabilitacionInvalida("La inspección se registra sobre una habilitación provisoria.")


async def registrar_inspeccion(
    session: AsyncSession,
    alcance: Alcance,
    id_habilitacion: uuid.UUID,
    *,
    fecha: date,
    inspector: str,
    conforme: bool,
    observaciones: str,
    acta_nombre: str,
    acta: bytes | None,
    maximo_bytes: int,
) -> HabilitacionModel:
    """Carga a mano una inspección hecha sin ruta. Las de una ruta entran con el inspector."""
    a = await exigir_opera(session, alcance)
    h = await _habilitacion(session, id_habilitacion, bloquear=True)
    tipo = ""
    if acta:
        if len(acta) > maximo_bytes:
            raise HabilitacionInvalida(f"El acta supera {maximo_bytes // (1024 * 1024)} MB.")
        detectado = tipo_por_contenido(acta)
        if detectado is None:
            raise HabilitacionInvalida("El acta tiene que ser una foto (JPG, PNG, WebP) o un PDF.")
        tipo = detectado
    aplicar_inspeccion(
        session,
        alcance.actor,
        h,
        parametros(a.config),
        fecha=fecha,
        inspector=inspector,
        conforme=conforme,
        observaciones=observaciones,
        acta=(nombre_archivo(acta_nombre), tipo, acta) if acta else None,
    )
    await session.commit()
    return h


def aplicar_inspeccion(
    session: AsyncSession,
    actor: Actor,
    h: HabilitacionModel,
    p: Parametros,
    *,
    fecha: date,
    inspector: str,
    conforme: bool,
    observaciones: str,
    acta: tuple[str, str, bytes] | None = None,
) -> None:
    """El resultado de una inspección, venga de una ruta o cargado a mano. No hace commit.
    Conforme habilita la definitiva; no conforme abre el plazo para subsanar."""
    _exigir_inspeccionable(h)
    dia = _hoy()
    if fecha > dia:
        raise HabilitacionInvalida("La fecha de la inspección no puede ser posterior a hoy.")
    if fecha < h.provisoria_en:
        raise HabilitacionInvalida("La inspección no puede ser anterior a la provisoria.")
    quien = " ".join((inspector or "").split())[:120]
    if len(quien) < 3:
        raise HabilitacionInvalida("Escribí quién inspeccionó.")
    obs = (observaciones or "").strip()[:4000]
    if not conforme and len(obs) < 5:
        raise HabilitacionInvalida("Escribí qué tiene que subsanar el comercio.")
    session.add(
        InspeccionModel(
            id=uuid.uuid4(),
            habilitacion_id=h.id,
            fecha=fecha,
            inspector=quien,
            conforme=conforme,
            observaciones=obs,
            acta_nombre=acta[0] if acta else "",
            acta_tipo=acta[1] if acta else "",
            acta=acta[2] if acta else None,
            registrada_por=_firma(actor),
            registrada_en=ahora_utc(),
        )
    )
    anterior = h.estado
    if conforme:
        h.inspeccion_conforme = True
        detalle = f"Inspección conforme del {fecha:%d/%m/%Y} ({quien})."
    else:
        h.inspeccion_conforme = False
        h.estado = EstadoHabilitacion.CON_OBSERVACIONES.value
        h.observaciones = obs
        h.subsanar_hasta = fecha_limite_subsanar(dia, p)
        detalle = (
            f"Inspección no conforme del {fecha:%d/%m/%Y} ({quien}). Subsanar hasta el "
            f"{h.subsanar_hasta:%d/%m/%Y}: {obs}"
        )
    h.inspeccion_pedida_en = None
    h.actualizado_en = ahora_utc()
    _historial(session, h, anterior, detalle, _firma(actor))
    _evento(
        session,
        actor,
        "habilitaciones.inspeccion",
        "habilitacion",
        str(h.id),
        {"fecha": fecha.isoformat(), "inspector": quien, "conforme": conforme},
    )


async def otorgar_definitiva(
    session: AsyncSession, cfg: Settings, alcance: Alcance, id_habilitacion: uuid.UUID
) -> Resultado[HabilitacionModel]:
    a = await exigir_opera(session, alcance)
    h = await _habilitacion(session, id_habilitacion, bloquear=True)
    p = parametros(a.config)
    dia = _hoy()
    impedimento = puede_definitiva(
        EstadoHabilitacion(h.estado), h.inspeccion_conforme, h.vence_el, dia, p
    )
    if impedimento:
        raise HabilitacionInvalida(impedimento)
    anterior = h.estado
    h.estado = EstadoHabilitacion.DEFINITIVA.value
    h.definitiva_en = dia
    h.vence_el = vencimiento_definitiva(dia, p)
    h.observaciones = ""
    h.subsanar_hasta = None
    h.actualizado_en = ahora_utc()
    vence = f"; vence el {h.vence_el:%d/%m/%Y}" if h.vence_el else "; no vence"
    _historial(
        session,
        h,
        anterior,
        f"Habilitación definitiva otorgada{vence}. Falta el decreto.",
        _firma(alcance.actor),
    )
    _evento(
        session,
        alcance.actor,
        "habilitaciones.definitiva",
        "habilitacion",
        str(h.id),
        {"vence": h.vence_el.isoformat() if h.vence_el else None},
    )
    await session.commit()
    s = await _solicitud(session, h.solicitud_id)
    cuerpo = (
        f"Se otorgó la habilitación definitiva de «{h.nombre}"
        f"»{' hasta el ' + format(h.vence_el, '%d/%m/%Y') if h.vence_el else ''}. "
        f"El decreto lo firma la Intendencia.\n\nCódigo de la habilitación: {h.codigo}"
    )
    return Resultado(h, [_correo(s, cfg, cuerpo, None)])


async def _numero_libre(session: AsyncSession, anio: int, numero: int) -> None:
    """El número de decreto es de la serie de la Intendencia: no puede estar en otro decreto de
    habilitaciones ni en uno de Gasto."""
    for modelo in (DecretoModel, DecretoGastoModel):
        usado = (
            await session.execute(
                select(modelo.id).where(modelo.anio == anio, modelo.numero == numero)
            )
        ).first()
        if usado is not None:
            raise Repetido(f"El decreto n.º {numero}/{anio} ya está registrado.")


def _validar_decreto(numero: int, fecha: date, firmante: str) -> str:
    if not 1 <= numero <= 999_999:
        raise HabilitacionInvalida("El número de decreto va de 1 a 999.999.")
    if fecha > _hoy():
        raise HabilitacionInvalida("La fecha del decreto no puede ser posterior a hoy.")
    limpio = " ".join((firmante or "").split())[:200]
    if len(limpio) < 3:
        raise HabilitacionInvalida("Escribí quién firma el decreto.")
    return limpio


async def registrar_decreto(
    session: AsyncSession,
    alcance: Alcance,
    id_habilitacion: uuid.UUID,
    *,
    numero: int,
    fecha: date,
    firmante: str,
    deja_sin_efecto_id: uuid.UUID | None,
) -> DecretoModel:
    """Registra el decreto que otorga la definitiva, con el número que le dio la Intendencia. El
    texto sale de la plantilla vigente y queda guardado tal cual."""
    a = await exigir_opera(session, alcance)
    h = await _habilitacion(session, id_habilitacion, bloquear=True)
    if h.estado != EstadoHabilitacion.DEFINITIVA.value:
        raise HabilitacionInvalida("El decreto se registra sobre una habilitación definitiva.")
    firma = _validar_decreto(numero, fecha, firmante)
    assert h.definitiva_en is not None
    if fecha < h.definitiva_en:
        raise HabilitacionInvalida("El decreto no puede ser anterior a la definitiva.")
    previos = await decretos_de(session, h.id)
    anulados = {d.deja_sin_efecto_id for d in previos if d.deja_sin_efecto_id}
    vigentes = [d for d in previos if d.tipo == "OTORGA" and d.id not in anulados]
    if deja_sin_efecto_id is None and vigentes:
        raise HabilitacionInvalida(
            "La habilitación ya tiene su decreto. Para corregirlo, registrá uno nuevo que lo deje "
            "sin efecto."
        )
    if deja_sin_efecto_id is not None and deja_sin_efecto_id not in {d.id for d in vigentes}:
        raise HabilitacionInvalida(
            "El decreto a dejar sin efecto no es uno vigente de esta habilitación."
        )
    await _numero_libre(session, fecha.year, numero)
    cfg = a.config
    texto = texto_decreto(
        cfg.plantilla_decreto,
        {
            "numero": str(numero),
            "anio": str(fecha.year),
            "fecha": f"{fecha:%d/%m/%Y}",
            "nombre": h.nombre,
            "rubro": h.rubro,
            "domicilio": h.domicilio,
            "firmante": firma,
        },
    )
    if deja_sin_efecto_id is not None:
        anterior = next(d for d in vigentes if d.id == deja_sin_efecto_id)
        texto += f"\n\nDeja sin efecto el Decreto n.º {anterior.numero}/{anterior.anio}."
    dec = DecretoModel(
        id=uuid.uuid4(),
        habilitacion_id=h.id,
        tipo="OTORGA",
        anio=fecha.year,
        numero=numero,
        fecha=fecha,
        firmante=firma,
        texto=texto,
        plantilla_version=cfg.plantilla_version,
        deja_sin_efecto_id=deja_sin_efecto_id,
        registrado_por=_firma(alcance.actor),
        registrado_en=ahora_utc(),
    )
    session.add(dec)
    _historial(
        session,
        h,
        h.estado,
        f"Decreto n.º {numero}/{fecha.year} del {fecha:%d/%m/%Y}"
        + (" (deja sin efecto uno anterior)." if deja_sin_efecto_id else "."),
        _firma(alcance.actor),
    )
    _evento(
        session,
        alcance.actor,
        "habilitaciones.decreto",
        "decreto",
        str(dec.id),
        {"habilitacion": str(h.id), "numero": f"{numero}/{fecha.year}"},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(f"El decreto n.º {numero}/{fecha.year} ya está registrado.") from exc
    return dec


async def dar_de_baja(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    id_habilitacion: uuid.UUID,
    *,
    motivo: str,
    numero: int,
    fecha: date,
    firmante: str,
) -> Resultado[DecretoModel]:
    """Deja sin efecto la habilitación con el decreto de baja: la verificación pública pasa a
    mostrarla no vigente."""
    a = await exigir_opera(session, alcance)
    h = await _habilitacion(session, id_habilitacion, bloquear=True)
    if h.estado == EstadoHabilitacion.SIN_EFECTO.value:
        raise HabilitacionInvalida("La habilitación ya está sin efecto.")
    texto_motivo = (motivo or "").strip()[:2000]
    if len(texto_motivo) < 5:
        raise HabilitacionInvalida("Escribí el motivo de la baja.")
    firma = _validar_decreto(numero, fecha, firmante)
    if fecha < h.provisoria_en:
        raise HabilitacionInvalida("El decreto no puede ser anterior a la habilitación.")
    await _numero_libre(session, fecha.year, numero)
    texto = (
        f"DECRETO N.º {numero}/{fecha.year}\n\nRivadavia, San Juan, {fecha:%d/%m/%Y}.\n\n"
        f'Deja sin efecto la habilitación comercial del establecimiento "{h.nombre}", rubro '
        f"{h.rubro}, sito en {h.domicilio}.\n\nMotivo: {texto_motivo}\n\n"
        f"____________________\n{firma}"
    )
    dec = DecretoModel(
        id=uuid.uuid4(),
        habilitacion_id=h.id,
        tipo="BAJA",
        anio=fecha.year,
        numero=numero,
        fecha=fecha,
        firmante=firma,
        texto=texto,
        plantilla_version=a.config.plantilla_version,
        deja_sin_efecto_id=None,
        registrado_por=_firma(alcance.actor),
        registrado_en=ahora_utc(),
    )
    session.add(dec)
    anterior = h.estado
    h.estado = EstadoHabilitacion.SIN_EFECTO.value
    h.actualizado_en = ahora_utc()
    _historial(
        session,
        h,
        anterior,
        f"Dada de baja por el Decreto n.º {numero}/{fecha.year}. Motivo: {texto_motivo}",
        _firma(alcance.actor),
    )
    _evento(
        session,
        alcance.actor,
        "habilitaciones.baja",
        "habilitacion",
        str(h.id),
        {"decreto": f"{numero}/{fecha.year}", "motivo": texto_motivo},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(f"El decreto n.º {numero}/{fecha.year} ya está registrado.") from exc
    s = await _solicitud(session, h.solicitud_id)
    cuerpo = (
        f"La habilitación comercial de «{h.nombre}» fue dada de baja. Motivo:\n\n{texto_motivo}"
    )
    return Resultado(dec, [_correo(s, cfg, cuerpo, None)])


# --- Consultas de habilitaciones ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaHabilitacion:
    habilitacion: HabilitacionModel
    estado: str  # el efectivo (vencida o caducada si pasó el plazo)
    alerta: Alerta | None


def fila(h: HabilitacionModel, p: Parametros, dia: date | None = None) -> FilaHabilitacion:
    """Estado que se muestra (vencida/caducada se calculan) y lo que hay que hacer."""
    dia = dia or _hoy()
    est = EstadoHabilitacion(h.estado)
    return FilaHabilitacion(
        h,
        estado_efectivo(est, h.vence_el, dia, p),
        alerta(est, h.vence_el, h.subsanar_hasta, h.inspeccion_conforme, dia, p),
    )


async def fila_actual(session: AsyncSession, h: HabilitacionModel) -> FilaHabilitacion:
    return fila(h, parametros(await configuracion(session)))


async def listar(
    session: AsyncSession,
    alcance: Alcance,
    *,
    estado: str,
    q: str,
    solo_pendientes: bool,
) -> list[FilaHabilitacion]:
    """La bandeja abre por lo que hay que hacer (vencidas, por vencer, sin inspección, listas
    para la definitiva); con un filtro o «ver todas», lista todo."""
    a = await exigir_ve(session, alcance)
    p = parametros(a.config)
    dia = _hoy()
    consulta = select(HabilitacionModel).order_by(
        HabilitacionModel.vence_el.asc().nulls_last(), HabilitacionModel.creada_en.desc()
    )
    texto = " ".join((q or "").split())
    if texto:
        patron = f"%{texto}%"
        consulta = consulta.where(
            or_(
                HabilitacionModel.nombre.ilike(patron),
                HabilitacionModel.domicilio.ilike(patron),
                HabilitacionModel.codigo.ilike(patron),
                HabilitacionModel.rubro.ilike(patron),
            )
        )
    salida: list[FilaHabilitacion] = []
    for h in (await session.execute(consulta.limit(2000))).scalars():
        f = fila(h, p, dia)
        efectivo, aviso = f.estado, f.alerta
        if estado and efectivo != estado:
            continue
        if solo_pendientes and not estado and not texto and aviso is None:
            continue
        salida.append(FilaHabilitacion(h, efectivo, aviso))
    return salida[:500]


MAXIMO_INSPECCIONES = 200


async def inspecciones(
    session: AsyncSession, alcance: Alcance
) -> tuple[list[FilaHabilitacion], list[tuple[InspeccionModel, HabilitacionModel]]]:
    """Las habilitaciones que esperan una inspección conforme y las últimas inspecciones hechas."""
    a = await exigir_ve(session, alcance)
    p = parametros(a.config)
    dia = _hoy()
    esperan = await session.scalars(
        select(HabilitacionModel)
        .where(
            HabilitacionModel.estado.in_(
                (EstadoHabilitacion.PROVISORIA.value, EstadoHabilitacion.CON_OBSERVACIONES.value)
            ),
            ~HabilitacionModel.inspeccion_conforme,
        )
        .order_by(HabilitacionModel.vence_el.asc().nulls_last())
        .limit(500)
    )
    hechas = await session.execute(
        select(InspeccionModel, HabilitacionModel)
        .join(HabilitacionModel, HabilitacionModel.id == InspeccionModel.habilitacion_id)
        .order_by(InspeccionModel.fecha.desc(), InspeccionModel.registrada_en.desc())
        .limit(MAXIMO_INSPECCIONES)
    )
    return [fila(h, p, dia) for h in esperan], [(i, h) for i, h in hechas]


async def decretos_de(session: AsyncSession, id_habilitacion: uuid.UUID) -> list[DecretoModel]:
    return list(
        (
            await session.execute(
                select(DecretoModel)
                .where(DecretoModel.habilitacion_id == id_habilitacion)
                .order_by(DecretoModel.registrado_en)
            )
        ).scalars()
    )


@dataclass(frozen=True, slots=True)
class FichaHabilitacion:
    habilitacion: HabilitacionModel
    estado: str
    vigente: bool
    alerta: Alerta | None
    solicitud: SolicitudModel
    inspecciones: list[InspeccionModel]
    decretos: list[DecretoModel]
    anulados: set[uuid.UUID]
    historial: list[HistorialHabilitacionModel]
    requisitos_rubro: list[str]
    prorroga: str | None  # None si se puede prorrogar; si no, el motivo
    definitiva: str | None
    parametros: Parametros


async def ficha(
    session: AsyncSession, alcance: Alcance, id_habilitacion: uuid.UUID
) -> FichaHabilitacion:
    a = await exigir_ve(session, alcance)
    h = await _habilitacion(session, id_habilitacion)
    p = parametros(a.config)
    dia = _hoy()
    est = EstadoHabilitacion(h.estado)
    inspecciones = (
        await session.execute(
            select(InspeccionModel)
            .where(InspeccionModel.habilitacion_id == h.id)
            .order_by(InspeccionModel.registrada_en.desc())
        )
    ).scalars()
    historial = (
        await session.execute(
            select(HistorialHabilitacionModel)
            .where(HistorialHabilitacionModel.habilitacion_id == h.id)
            .order_by(HistorialHabilitacionModel.fecha.desc())
        )
    ).scalars()
    decs = await decretos_de(session, h.id)
    return FichaHabilitacion(
        habilitacion=h,
        estado=estado_efectivo(est, h.vence_el, dia, p),
        vigente=vigente(est, h.vence_el, dia, p),
        alerta=alerta(est, h.vence_el, h.subsanar_hasta, h.inspeccion_conforme, dia, p),
        solicitud=await _solicitud(session, h.solicitud_id),
        inspecciones=list(inspecciones),
        decretos=decs,
        anulados={d.deja_sin_efecto_id for d in decs if d.deja_sin_efecto_id},
        historial=list(historial),
        requisitos_rubro=await requisitos_de(session, h.rubro),
        prorroga=puede_prorrogar(est, h.prorrogas_usadas, h.vence_el, dia, p),
        definitiva=puede_definitiva(est, h.inspeccion_conforme, h.vence_el, dia, p),
        parametros=p,
    )


async def acta(
    session: AsyncSession, alcance: Alcance, id_inspeccion: uuid.UUID
) -> InspeccionModel:
    await exigir_ve(session, alcance)
    i = await session.get(InspeccionModel, id_inspeccion, options=[undefer(InspeccionModel.acta)])
    if i is None or not i.acta_tipo:
        raise NoExiste("El acta no existe.")
    return i


async def decreto(
    session: AsyncSession, alcance: Alcance, id_decreto: uuid.UUID
) -> tuple[DecretoModel, HabilitacionModel]:
    await exigir_ve(session, alcance)
    d = await session.get(DecretoModel, id_decreto)
    if d is None:
        raise NoExiste("El decreto no existe.")
    return d, await _habilitacion(session, d.habilitacion_id)


@dataclass(frozen=True, slots=True)
class Verificacion:
    habilitacion: HabilitacionModel
    estado: str
    vigente: bool


async def verificar(session: AsyncSession, codigo: str) -> Verificacion:
    """Público: si la habilitación está vigente. Solo nombre, domicilio, rubro y vigencia."""
    from municipal.modules.habilitaciones.domain.reglas import codigo_valido, normalizar_codigo

    cod = normalizar_codigo(codigo)
    if not codigo_valido(cod):
        raise NoExiste("No encontramos esa habilitación.")
    h = (
        await session.execute(select(HabilitacionModel).where(HabilitacionModel.codigo == cod))
    ).scalar_one_or_none()
    if h is None:
        raise NoExiste("No encontramos esa habilitación.")
    p = parametros(await configuracion(session))
    est = EstadoHabilitacion(h.estado)
    dia = _hoy()
    return Verificacion(
        h, estado_efectivo(est, h.vence_el, dia, p), vigente(est, h.vence_el, dia, p)
    )


async def habilitacion_de_solicitud(
    session: AsyncSession, s: SolicitudModel
) -> tuple[HabilitacionModel, str] | None:
    h = (
        await session.execute(
            select(HabilitacionModel).where(HabilitacionModel.solicitud_id == s.id)
        )
    ).scalar_one_or_none()
    if h is None:
        return None
    p = parametros(await configuracion(session))
    return h, estado_efectivo(EstadoHabilitacion(h.estado), h.vence_el, _hoy(), p)


def etiqueta_solicitud(estado: str) -> str:
    return ETIQUETA_SOLICITUD[EstadoSolicitud(estado)]


def etiqueta_habilitacion(estado: str) -> str:
    return ETIQUETA_HABILITACION.get(estado, estado)
