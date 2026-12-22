"""Correo de liquidaciones: configuración del buzón, lectura (diaria o a pedido) y bandeja de
revisión. Ver `domain/correo.py`.

Quién: el buzón lo configuran Tesorería o un administrador (como los canales); «Leer ahora» y la
revisión de la bandeja, la oficina de Tesorería; consulta quien ve Bancos. La lectura diaria la
hace el servidor solo (sin usuario), si está prendida con ``MUNICIPAL_CORREO_LECTURA_PROGRAMADA``.

La contraseña del correo se guarda cifrada (`shared/infrastructure/cifrado.py`), nunca vuelve a
la pantalla y no se escribe en los logs ni en la auditoría.
"""

from __future__ import annotations

import asyncio
import imaplib
import logging
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from municipal.config import get_settings
from municipal.modules.bancos.application.servicio import (
    NoExiste,
    SinPermisoBancos,
    acceso,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.correo import (
    CARPETA_SUBIDA,
    HORA_POR_DEFECTO,
    INICIO_ADJUNTO,
    PREFIJO_SUBIDA,
    Estado,
    MensajeLeido,
    coincide,
    leer_carpetas,
    leer_encabezado,
    leer_estado,
    leer_frases,
    leer_hora,
    leer_mensaje,
    resumen_lectura,
    tipo_real,
    toca_leer,
    validar_archivos,
    validar_nota,
    validar_origen,
    validar_puerto,
    validar_servidor,
    validar_usuario,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.modules.bancos.infrastructure import imap
from municipal.modules.bancos.infrastructure.models import (
    CorreoAdjuntoModel,
    CorreoCarpetaModel,
    CorreoConfigModel,
    CorreoMensajeModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.identidad.domain.actor import Actor
from municipal.shared.domain.tiempo import ahora_local, ahora_utc
from municipal.shared.infrastructure import cifrado

logger = logging.getLogger(__name__)

DIAS_PRIMERA_LECTURA = 7  # la primera vez (o si el buzón cambió) se miran los últimos 7 días
MAXIMO_POR_LECTURA = 500  # correos revisados por vez; el resto queda para la próxima
MAXIMO_LISTA = 200
CANDADO = "bancos.correo.lectura"
SISTEMA = Actor(id="sistema", nombre="Lectura programada del correo", email="", roles=frozenset())


@dataclass(frozen=True, slots=True)
class VistaConfig:
    servidor: str
    puerto: int
    usuario: str
    tiene_clave: bool
    carpetas: list[str]
    frases: list[str]
    hora: time
    activo: bool
    ultima_lectura_en: datetime | None
    ultimo_resultado: str
    ultimo_ok: bool | None
    actualizado_en: datetime | None
    actualizado_por: str | None
    programada: bool  # el servidor tiene prendida la lectura diaria
    hay_clave_servidor: bool  # el servidor tiene la clave para cifrar la contraseña
    administra: bool
    opera: bool


async def _config(session: AsyncSession, *, bloquear: bool = False) -> CorreoConfigModel:
    c = await session.get(CorreoConfigModel, 1, with_for_update=bloquear)
    if c is None:  # la migración la crea; esto solo pasa si alguien la borró a mano
        raise NoExiste("Falta la configuración del correo: volvé a correr las migraciones.")
    return c


def _carpetas(c: CorreoConfigModel) -> list[str]:
    return [x for x in c.carpeta.splitlines() if x.strip()] or ["INBOX"]


def _frases(c: CorreoConfigModel) -> list[str]:
    return [f for f in c.frases.splitlines() if f.strip()]


def _vista(c: CorreoConfigModel, administra: bool, opera: bool) -> VistaConfig:
    return VistaConfig(
        servidor=c.servidor,
        puerto=c.puerto,
        usuario=c.usuario,
        tiene_clave=bool(c.clave_cifrada),
        carpetas=_carpetas(c),
        frases=_frases(c),
        hora=c.hora,
        activo=c.activo,
        ultima_lectura_en=c.ultima_lectura_en,
        ultimo_resultado=c.ultimo_resultado,
        ultimo_ok=c.ultimo_ok,
        actualizado_en=c.actualizado_en,
        actualizado_por=c.actualizado_por,
        programada=get_settings().correo_lectura_programada,
        hay_clave_servidor=cifrado.hay_clave(),
        administra=administra,
        opera=opera,
    )


async def ver_config(session: AsyncSession, alcance: Alcance) -> VistaConfig:
    a = await exigir_ve(session, alcance)
    return _vista(await _config(session), a.administra, a.opera)


async def guardar_config(
    session: AsyncSession,
    alcance: Alcance,
    *,
    servidor: str,
    puerto: int | str,
    usuario: str,
    clave: str | None,
    carpeta: str,
    frases: str,
    hora: str,
    activo: bool,
) -> VistaConfig:
    """Guarda el buzón. Con la contraseña vacía se mantiene la que estaba."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoBancos("El correo lo configuran Tesorería o un administrador.")
    srv = validar_servidor(servidor)
    prt = validar_puerto(puerto)
    usr = validar_usuario(usuario)
    carpetas = leer_carpetas(carpeta)
    carp = "\n".join(carpetas)
    lista = leer_frases(frases)
    hr = leer_hora(hora) if (hora or "").strip() else HORA_POR_DEFECTO
    clave_nueva = clave or ""
    if len(clave_nueva) > 200:
        raise BancoInvalido("La contraseña tiene hasta 200 caracteres.")
    c = await _config(session, bloquear=True)
    if clave_nueva:
        try:
            c.clave_cifrada = cifrado.cifrar(clave_nueva)
        except cifrado.SinClaveDeCifrado as exc:
            raise BancoInvalido(str(exc)) from exc
    if activo and not c.clave_cifrada:
        raise BancoInvalido(
            "Para prender la lectura diaria cargá la contraseña del correo (o dejala apagada y "
            "cargala después)."
        )
    if (srv, prt, usr) != (c.servidor, c.puerto, c.usuario):
        # Otro buzón: se vuelve a empezar desde los últimos días en todas las carpetas.
        await session.execute(delete(CorreoCarpetaModel))
    else:
        await session.execute(
            delete(CorreoCarpetaModel).where(CorreoCarpetaModel.nombre.not_in(carpetas))
        )
    anterior = {
        "servidor": c.servidor,
        "usuario": c.usuario,
        "carpeta": c.carpeta,
        "activo": c.activo,
    }
    c.servidor, c.puerto, c.usuario, c.carpeta = srv, prt, usr, carp
    c.frases = "\n".join(lista)
    c.hora = hr
    c.activo = bool(activo)
    c.actualizado_en = ahora_utc()
    c.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "bancos.correo.config",
        "correo_config",
        "1",
        {
            "anterior": anterior,
            "servidor": srv,
            "puerto": prt,
            "usuario": usr,
            "carpetas": carpetas,
            "frases": lista,
            "hora": hr.strftime("%H:%M"),
            "activo": c.activo,
            "cambio_clave": bool(clave_nueva),  # nunca la contraseña
        },
    )
    await session.commit()
    return _vista(c, a.administra, a.opera)


def _datos(c: CorreoConfigModel) -> imap.DatosBuzon:
    if not c.servidor or not c.usuario:
        raise BancoInvalido("Primero cargá el servidor y el usuario del correo en Configuración.")
    if not c.clave_cifrada:
        raise BancoInvalido("Falta la contraseña del correo: cargala en Configuración.")
    return imap.DatosBuzon(
        servidor=c.servidor,
        puerto=c.puerto,
        usuario=c.usuario,
        clave=cifrado.descifrar(c.clave_cifrada),
        timeout=get_settings().correo_imap_timeout_segundos,
    )


def _probar(datos: imap.DatosBuzon, carpetas: list[str]) -> list[tuple[str, int | None]]:
    """Cuántos correos de los últimos días hay en cada carpeta (None: la carpeta no existe)."""
    buzon = imap.abrir_buzon(datos)
    salida: list[tuple[str, int | None]] = []
    try:
        for carpeta in carpetas:
            try:
                buzon.elegir(carpeta)
            except imap.ErrorDeCorreo:
                salida.append((carpeta, None))
                continue
            salida.append((carpeta, len(buzon.uids_desde(None, DIAS_PRIMERA_LECTURA))))
        return salida
    finally:
        buzon.cerrar()


async def probar(session: AsyncSession, alcance: Alcance) -> str:
    """Entra al buzón con lo guardado, sin traer nada."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoBancos("El correo lo configuran Tesorería o un administrador.")
    c = await _config(session)
    try:
        datos = _datos(c)
        por_carpeta = await asyncio.to_thread(_probar, datos, _carpetas(c))
    except (imap.ErrorDeCorreo, cifrado.SinClaveDeCifrado) as exc:
        raise BancoInvalido(str(exc)) from exc
    except (OSError, imaplib.IMAP4.error) as exc:
        logger.warning("Prueba del correo: falló la conexión (%s)", type(exc).__name__)
        raise BancoInvalido("Se cortó la conexión con el correo: probá de nuevo.") from exc
    partes = [f"«{carpeta}»: {'no existe' if n is None else n}" for carpeta, n in por_carpeta]
    texto = (
        f"Conexión correcta con {c.servidor}. Correos de los últimos {DIAS_PRIMERA_LECTURA} días: "
        + "; ".join(partes)
        + "."
    )
    if any(n is None for _, n in por_carpeta):
        texto += " Revisá el nombre de las carpetas que no existen."
    return texto


# --- Lectura -----------------------------------------------------------------------------------


@dataclass(slots=True)
class Lote:
    """Lo traído de una carpeta."""

    carpeta: str
    uidvalidity: int | None = None
    ultimo_uid: int | None = None
    revisados: int = 0
    quedan: bool = False
    error: str = ""
    mensajes: list[tuple[int, MensajeLeido]] = field(default_factory=list)


def _traer(
    datos: imap.DatosBuzon,
    carpetas: list[str],
    estados: dict[str, tuple[int | None, int | None]],
    frases: list[str],
) -> list[Lote]:
    """Bloqueante (corre en un hilo). Trae, de cada carpeta, solo los correos que coinciden con
    las frases. Una carpeta que no existe no corta la lectura de las demás."""
    buzon = imap.abrir_buzon(datos)
    lotes: list[Lote] = []
    resto = MAXIMO_POR_LECTURA
    try:
        for carpeta in carpetas:
            lote = Lote(carpeta=carpeta)
            lotes.append(lote)
            try:
                validez = buzon.elegir(carpeta)
            except imap.ErrorDeCorreo as exc:
                lote.error = str(exc)
                continue
            anterior, ultimo = estados.get(carpeta, (None, None))
            desde = ultimo if anterior is not None and validez == anterior else None
            lote.uidvalidity, lote.ultimo_uid = validez, desde
            uids = buzon.uids_desde(desde, DIAS_PRIMERA_LECTURA)
            lote.quedan = len(uids) > resto
            for uid in uids[: max(resto, 0)]:
                remitente, asunto = leer_encabezado(buzon.encabezado(uid))
                if coincide(remitente, asunto, frases):
                    lote.mensajes.append((uid, leer_mensaje(buzon.traer(uid), uid)))
                lote.revisados += 1
                lote.ultimo_uid = uid
            resto -= lote.revisados
        return lotes
    finally:
        buzon.cerrar()


@dataclass(frozen=True, slots=True)
class ResultadoLectura:
    revisados: int
    guardados: int
    repetidos: int
    texto: str


async def _guardar_falla(session: AsyncSession, mensaje: str) -> None:
    c = await _config(session, bloquear=True)
    c.ultima_lectura_en = ahora_utc()
    c.ultimo_resultado = mensaje
    c.ultimo_ok = False
    await session.commit()


async def _leer(session: AsyncSession, actor: Actor, *, programada: bool) -> ResultadoLectura:
    libre = await session.scalar(
        text("SELECT pg_try_advisory_xact_lock(hashtext(:clave))"), {"clave": CANDADO}
    )
    if not libre:
        raise BancoInvalido("Ya se está leyendo el correo: probá de nuevo en un minuto.")
    c = await _config(session)
    frases = _frases(c)
    carpetas = _carpetas(c)
    estados = {
        e.nombre: (e.uidvalidity, e.ultimo_uid)
        for e in (await session.scalars(select(CorreoCarpetaModel))).all()
    }
    try:
        datos = _datos(c)
        lotes = await asyncio.to_thread(_traer, datos, carpetas, estados, frases)
    except (imap.ErrorDeCorreo, cifrado.SinClaveDeCifrado) as exc:
        logger.warning("Lectura del correo: %s", exc)
        await session.rollback()
        await _guardar_falla(session, str(exc))
        raise BancoInvalido(str(exc)) from exc
    except (OSError, imaplib.IMAP4.error) as exc:
        logger.warning("Lectura del correo: se cortó la conexión (%s)", type(exc).__name__)
        mensaje = "Se cortó la conexión con el correo: se vuelve a intentar en la próxima lectura."
        await session.rollback()
        await _guardar_falla(session, mensaje)
        raise BancoInvalido(mensaje) from exc
    if all(lote.error for lote in lotes):
        mensaje = " ".join(lote.error for lote in lotes)
        await session.rollback()
        await _guardar_falla(session, mensaje)
        raise BancoInvalido(mensaje)
    traidos = [(lote.carpeta, uid, m) for lote in lotes for uid, m in lote.mensajes]
    ids = [m.message_id for _, _, m in traidos]
    ya = (
        set(
            (
                await session.scalars(
                    select(CorreoMensajeModel.message_id).where(
                        CorreoMensajeModel.message_id.in_(ids)
                    )
                )
            ).all()
        )
        if ids
        else set()
    )
    ahora = ahora_utc()
    guardados = 0
    for carpeta, uid, m in traidos:
        if m.message_id in ya:
            continue
        ya.add(m.message_id)
        mid = uuid.uuid4()
        session.add(
            CorreoMensajeModel(
                id=mid,
                message_id=m.message_id,
                carpeta=carpeta,
                uid=uid,
                remitente=m.remitente,
                asunto=m.asunto,
                recibido_en=m.fecha,
                texto=m.texto,
                omitidos="\n".join(m.omitidos),
                estado=Estado.PENDIENTE.value,
                nota="",
                leido_en=ahora,
            )
        )
        await session.flush()
        for adj in m.adjuntos:
            session.add(
                CorreoAdjuntoModel(
                    id=uuid.uuid4(),
                    mensaje_id=mid,
                    nombre=adj.nombre,
                    tipo=adj.tipo,
                    tamanio=len(adj.contenido),
                    contenido=adj.contenido,
                )
            )
        guardados += 1
    repetidos = len(traidos) - guardados
    for lote in lotes:
        if lote.error or lote.uidvalidity is None:
            continue
        estado = await session.get(CorreoCarpetaModel, lote.carpeta, with_for_update=True)
        if estado is None:
            estado = CorreoCarpetaModel(nombre=lote.carpeta)
            session.add(estado)
        estado.uidvalidity = lote.uidvalidity
        estado.ultimo_uid = lote.ultimo_uid
    revisados = sum(lote.revisados for lote in lotes)
    c = await _config(session, bloquear=True)
    c.ultima_lectura_en = ahora
    c.ultimo_resultado = resumen_lectura(
        revisados, guardados, repetidos, any(lote.quedan for lote in lotes)
    )
    errores = [lote.error for lote in lotes if lote.error]
    if errores:
        c.ultimo_resultado += " " + " ".join(errores)
    c.ultimo_ok = not errores
    _evento(
        session,
        actor,
        "bancos.correo.leer",
        "correo_config",
        "1",
        {
            "programada": programada,
            "revisados": revisados,
            "carpetas": {lote.carpeta: lote.revisados for lote in lotes},
            "guardados": guardados,
            "repetidos": repetidos,
        },
    )
    await session.commit()
    logger.info("Lectura del correo: %s revisados, %s a la bandeja", revisados, guardados)
    return ResultadoLectura(revisados, guardados, repetidos, c.ultimo_resultado)


async def leer_ahora(session: AsyncSession, alcance: Alcance) -> ResultadoLectura:
    await exigir_opera(session, alcance)
    return await _leer(session, alcance.actor, programada=False)


async def lectura_programada(session: AsyncSession, ahora: datetime | None = None) -> bool:
    """La llama el programador cada minuto. Lee una vez por día, pasada la hora configurada.

    Devuelve si leyó. Si la lectura falla, el día queda marcado igual (no se insiste cada
    minuto): el error se ve en la bandeja y se puede usar «Leer ahora».
    """
    local = ahora or ahora_local(get_settings().municipio_timezone)
    c = await _config(session)
    if not c.activo or not toca_leer(local, c.hora, c.ultimo_dia_programado):
        await session.rollback()
        return False
    c = await _config(session, bloquear=True)  # otro proceso puede haberse adelantado
    await session.refresh(c)
    if not c.activo or not toca_leer(local, c.hora, c.ultimo_dia_programado):
        await session.rollback()
        return False
    c.ultimo_dia_programado = local.date()
    await session.commit()
    try:
        await _leer(session, SISTEMA, programada=True)
    except BancoInvalido:
        await session.rollback()  # ya quedó guardado el error en ultimo_resultado
    return True


# --- Bandeja -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AdjuntoVista:
    id: uuid.UUID
    nombre: str
    tipo: str
    tamanio: int


@dataclass(frozen=True, slots=True)
class MensajeVista:
    m: CorreoMensajeModel
    adjuntos: list[AdjuntoVista]


@dataclass(frozen=True, slots=True)
class Bandeja:
    mensajes: list[MensajeVista]
    pendientes: int
    opera: bool


async def _adjuntos(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[AdjuntoVista]]:
    salida: dict[uuid.UUID, list[AdjuntoVista]] = {i: [] for i in ids}
    if not ids:
        return salida
    filas = await session.execute(
        select(
            CorreoAdjuntoModel.id,
            CorreoAdjuntoModel.mensaje_id,
            CorreoAdjuntoModel.nombre,
            CorreoAdjuntoModel.tipo,
            CorreoAdjuntoModel.tamanio,
            func.substr(CorreoAdjuntoModel.contenido, 1, INICIO_ADJUNTO),
        )
        .where(CorreoAdjuntoModel.mensaje_id.in_(ids))
        .order_by(CorreoAdjuntoModel.nombre)
    )
    for a_id, mensaje_id, nombre, tipo, tamanio, inicio in filas:
        salida[mensaje_id].append(AdjuntoVista(a_id, nombre, tipo_real(tipo, inicio), tamanio))
    return salida


async def bandeja(
    session: AsyncSession,
    alcance: Alcance,
    estado: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> Bandeja:
    a = await exigir_ve(session, alcance)
    q = select(CorreoMensajeModel).options(
        load_only(
            CorreoMensajeModel.id,
            CorreoMensajeModel.carpeta,
            CorreoMensajeModel.remitente,
            CorreoMensajeModel.asunto,
            CorreoMensajeModel.recibido_en,
            CorreoMensajeModel.omitidos,
            CorreoMensajeModel.texto,
            CorreoMensajeModel.estado,
            CorreoMensajeModel.nota,
            CorreoMensajeModel.leido_en,
            CorreoMensajeModel.revisado_por,
            CorreoMensajeModel.revisado_en,
        )
    )
    if estado:
        q = q.where(CorreoMensajeModel.estado == leer_estado(estado).value)
    tz = get_settings().municipio_timezone
    dia = func.date(
        func.timezone(
            tz, func.coalesce(CorreoMensajeModel.recibido_en, CorreoMensajeModel.leido_en)
        )
    )
    if desde:
        q = q.where(dia >= desde)
    if hasta:
        q = q.where(dia <= hasta)
    q = q.order_by(
        func.coalesce(CorreoMensajeModel.recibido_en, CorreoMensajeModel.leido_en).desc()
    ).limit(MAXIMO_LISTA)
    filas = list((await session.scalars(q)).all())
    adj = await _adjuntos(session, [m.id for m in filas])
    pendientes = await session.scalar(
        select(func.count())
        .select_from(CorreoMensajeModel)
        .where(CorreoMensajeModel.estado == Estado.PENDIENTE.value)
    )
    return Bandeja([MensajeVista(m, adj[m.id]) for m in filas], int(pendientes or 0), a.opera)


async def mensaje(session: AsyncSession, alcance: Alcance, id_mensaje: uuid.UUID) -> MensajeVista:
    await exigir_ve(session, alcance)
    m = await session.get(CorreoMensajeModel, id_mensaje)
    if m is None:
        raise NoExiste("El correo no existe.")
    return MensajeVista(m, (await _adjuntos(session, [m.id]))[m.id])


async def adjunto(
    session: AsyncSession, alcance: Alcance, id_mensaje: uuid.UUID, id_adjunto: uuid.UUID
) -> CorreoAdjuntoModel:
    await exigir_ve(session, alcance)
    a = await session.get(CorreoAdjuntoModel, id_adjunto)
    if a is None or a.mensaje_id != id_mensaje:
        raise NoExiste("El adjunto no existe.")
    return a


async def revisar(
    session: AsyncSession,
    alcance: Alcance,
    id_mensaje: uuid.UUID,
    *,
    estado: str,
    nota: str | None,
) -> MensajeVista:
    """Marca un correo como revisado o descartado (o lo vuelve a pendiente)."""
    await exigir_opera(session, alcance)
    nuevo = leer_estado(estado)
    limpia = validar_nota(nota)
    if nuevo is Estado.DESCARTADO and not limpia:
        raise BancoInvalido("Escribí por qué se descarta (por ejemplo «es publicidad»).")
    m = await session.get(CorreoMensajeModel, id_mensaje, with_for_update=True)
    if m is None:
        raise NoExiste("El correo no existe.")
    anterior = m.estado
    m.estado = nuevo.value
    m.nota = limpia
    if nuevo is Estado.PENDIENTE:
        m.revisado_por = None
        m.revisado_en = None
    else:
        m.revisado_por = _firma(alcance.actor)
        m.revisado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "bancos.correo.revisar",
        "correo_mensaje",
        str(m.id),
        {"anterior": anterior, "estado": nuevo.value, "nota": limpia},
    )
    await session.commit()
    return MensajeVista(m, (await _adjuntos(session, [m.id]))[m.id])


async def subir(
    session: AsyncSession,
    alcance: Alcance,
    *,
    origen: str,
    detalle: str | None,
    archivos: list[tuple[str, bytes]],
) -> MensajeVista:
    """Deja en la bandeja una liquidación bajada de la página del canal (no llegó por correo).

    Queda pendiente, como un correo más, con los archivos como adjuntos.
    """
    await exigir_opera(session, alcance)
    canal = validar_origen(origen)
    texto = validar_nota(detalle)
    adjuntos = validar_archivos(archivos)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    mid = uuid.uuid4()
    nombres = ", ".join(a.nombre for a in adjuntos)
    m = CorreoMensajeModel(
        id=mid,
        message_id=f"{PREFIJO_SUBIDA}{mid}",
        carpeta=CARPETA_SUBIDA,
        uid=0,
        remitente=f"Subida por {firma}"[:300],
        asunto=f"Liquidación {canal}: {nombres}"[:500],
        recibido_en=ahora,
        texto=texto,
        omitidos="",
        estado=Estado.PENDIENTE.value,
        nota="",
        leido_en=ahora,
    )
    session.add(m)
    await session.flush()
    for adj in adjuntos:
        session.add(
            CorreoAdjuntoModel(
                id=uuid.uuid4(),
                mensaje_id=mid,
                nombre=adj.nombre,
                tipo=adj.tipo,
                tamanio=len(adj.contenido),
                contenido=adj.contenido,
            )
        )
    _evento(
        session,
        alcance.actor,
        "bancos.correo.subir",
        "correo_mensaje",
        str(mid),
        {
            "canal": canal,
            "archivos": [{"nombre": a.nombre, "tamanio": len(a.contenido)} for a in adjuntos],
        },
    )
    await session.commit()
    return MensajeVista(m, (await _adjuntos(session, [mid]))[mid])
