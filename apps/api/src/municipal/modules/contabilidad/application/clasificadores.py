"""Alta, modificación y consulta de sectores, objetos del gasto y partidas, con auditoría."""

from __future__ import annotations

import unicodedata
from dataclasses import asdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.contabilidad.domain.clasificadores import (
    LARGO_NOMBRE_OBJETO,
    LARGO_NOMBRE_SECTOR,
    ClasificadorInvalido,
    DatosPartida,
    normalizar_codigo_partida,
    normalizar_codigo_sector,
    normalizar_prefijo_objeto,
    validar_nombre,
)
from municipal.modules.contabilidad.infrastructure.models import (
    ObjetoGastoModel,
    PartidaModel,
    SectorModel,
)
from municipal.modules.identidad.domain.actor import Actor
from municipal.shared.domain.tiempo import ahora_utc


class NoExiste(LookupError):
    pass


class Repetido(ClasificadorInvalido):
    """Ya existe un registro con ese código o nombre."""


def _evento(
    actor: Actor, accion: str, entidad: str, clave: str, datos: dict[str, Any]
) -> EventoAuditoria:
    return EventoAuditoria(
        ocurrido_en=ahora_utc(),
        actor_id=actor.id,
        accion=accion,
        entidad=entidad,
        entidad_id=clave,
        datos={**datos, "actor_nombre": actor.nombre},
    )


def _firma(actor: Actor) -> str:
    return actor.nombre or actor.id


# --- Sectores -------------------------------------------------------------------------------


async def listar_sectores(session: AsyncSession) -> list[SectorModel]:
    consulta = select(SectorModel).order_by(SectorModel.activo.desc(), SectorModel.nombre)
    return list((await session.execute(consulta)).scalars().all())


async def _nombre_sector_repetido(session: AsyncSession, nombre: str, excepto: str = "") -> bool:
    consulta = select(SectorModel.codigo).where(
        func.lower(SectorModel.nombre) == nombre.lower(), SectorModel.codigo != excepto
    )
    return (await session.execute(consulta)).first() is not None


async def crear_sector(
    session: AsyncSession, actor: Actor, codigo: str, nombre: str
) -> SectorModel:
    cod = normalizar_codigo_sector(codigo)
    nom = validar_nombre(nombre, "El nombre del sector", LARGO_NOMBRE_SECTOR)
    if await session.get(SectorModel, cod) is not None:
        raise Repetido(f"Ya existe un sector con el código {cod}.")
    if await _nombre_sector_repetido(session, nom):
        raise Repetido("Ya existe un sector con ese nombre.")
    fila = SectorModel(
        codigo=cod,
        nombre=nom,
        activo=True,
        actualizado_en=ahora_utc(),
        actualizado_por=_firma(actor),
    )
    session.add(fila)
    registrar_evento(session, _evento(actor, "crear_sector", "sector", cod, {"nombre": nom}))
    await session.commit()
    return fila


async def modificar_sector(
    session: AsyncSession, actor: Actor, codigo: str, nombre: str, activo: bool
) -> SectorModel:
    fila = await session.get(SectorModel, codigo.upper(), with_for_update=True)
    if fila is None:
        raise NoExiste(codigo)
    nom = validar_nombre(nombre, "El nombre del sector", LARGO_NOMBRE_SECTOR)
    if await _nombre_sector_repetido(session, nom, excepto=fila.codigo):
        raise Repetido("Ya existe un sector con ese nombre.")
    if fila.activo and not activo:
        en_uso = await session.scalar(
            select(func.count())
            .select_from(PartidaModel)
            .where(PartidaModel.sector_codigo == fila.codigo, PartidaModel.activo.is_(True))
        )
        if en_uso:
            raise ClasificadorInvalido(
                f"El sector tiene {en_uso} partidas directas activas. Reasignalas o "
                "desactivalas antes de desactivar el sector."
            )
    anterior = {"nombre": fila.nombre, "activo": fila.activo}
    nuevo = {"nombre": nom, "activo": activo}
    if anterior != nuevo:
        fila.nombre, fila.activo = nom, activo
        fila.actualizado_en, fila.actualizado_por = ahora_utc(), _firma(actor)
        registrar_evento(
            session,
            _evento(
                actor,
                "modificar_sector",
                "sector",
                fila.codigo,
                {"anterior": anterior, "nuevo": nuevo},
            ),
        )
    await session.commit()
    return fila


# --- Objetos del gasto ----------------------------------------------------------------------


async def listar_objetos(session: AsyncSession) -> list[ObjetoGastoModel]:
    consulta = select(ObjetoGastoModel).order_by(ObjetoGastoModel.prefijo)
    return list((await session.execute(consulta)).scalars().all())


async def crear_objeto(
    session: AsyncSession, actor: Actor, prefijo: str, nombre: str
) -> ObjetoGastoModel:
    pre = normalizar_prefijo_objeto(prefijo)
    nom = validar_nombre(nombre, "El nombre del objeto del gasto", LARGO_NOMBRE_OBJETO)
    if await session.get(ObjetoGastoModel, pre) is not None:
        raise Repetido(f"Ya existe un objeto del gasto con el código {pre}.")
    fila = ObjetoGastoModel(
        prefijo=pre,
        nombre=nom,
        activo=True,
        actualizado_en=ahora_utc(),
        actualizado_por=_firma(actor),
    )
    session.add(fila)
    registrar_evento(
        session, _evento(actor, "crear_objeto_gasto", "objeto_gasto", pre, {"nombre": nom})
    )
    await session.commit()
    return fila


async def modificar_objeto(
    session: AsyncSession, actor: Actor, prefijo: str, nombre: str, activo: bool
) -> ObjetoGastoModel:
    fila = await session.get(ObjetoGastoModel, prefijo, with_for_update=True)
    if fila is None:
        raise NoExiste(prefijo)
    nom = validar_nombre(nombre, "El nombre del objeto del gasto", LARGO_NOMBRE_OBJETO)
    if fila.activo and not activo:
        en_uso = await session.scalar(
            select(func.count())
            .select_from(PartidaModel)
            .where(PartidaModel.objeto_prefijo == fila.prefijo, PartidaModel.activo.is_(True))
        )
        if en_uso:
            raise ClasificadorInvalido(
                f"El objeto del gasto tiene {en_uso} partidas activas. Desactivalas antes."
            )
    anterior = {"nombre": fila.nombre, "activo": fila.activo}
    nuevo = {"nombre": nom, "activo": activo}
    if anterior != nuevo:
        fila.nombre, fila.activo = nom, activo
        fila.actualizado_en, fila.actualizado_por = ahora_utc(), _firma(actor)
        registrar_evento(
            session,
            _evento(
                actor,
                "modificar_objeto_gasto",
                "objeto_gasto",
                fila.prefijo,
                {"anterior": anterior, "nuevo": nuevo},
            ),
        )
    await session.commit()
    return fila


# --- Partidas -------------------------------------------------------------------------------


async def listar_partidas(
    session: AsyncSession,
    texto: str = "",
    tipo: str = "",
    objeto: str = "",
    sector: str = "",
    solo_activas: bool = False,
) -> list[PartidaModel]:
    consulta = select(PartidaModel).order_by(PartidaModel.codigo)
    if tipo:
        consulta = consulta.where(PartidaModel.tipo == tipo)
    if objeto:
        consulta = consulta.where(PartidaModel.objeto_prefijo == objeto)
    if sector == "compartida":
        consulta = consulta.where(PartidaModel.asignacion == "compartida")
    elif sector == "pendiente":
        consulta = consulta.where(
            PartidaModel.asignacion == "directa", PartidaModel.sector_codigo.is_(None)
        )
    elif sector:
        consulta = consulta.where(PartidaModel.sector_codigo == sector)
    if solo_activas:
        consulta = consulta.where(PartidaModel.activo.is_(True))
    filas = list((await session.execute(consulta)).scalars().all())
    if not texto.strip():
        return filas
    # Búsqueda sin distinguir tildes ni mayúsculas. El clasificador tiene cientos de partidas,
    # no miles: filtrar acá evita depender de extensiones de PostgreSQL.
    buscado = _plano(texto)
    digitos = "".join(c for c in texto if c.isdigit())
    return [
        f
        for f in filas
        if buscado in _plano(f.descripcion) or (digitos and f.codigo.startswith(digitos))
    ]


def _plano(texto: str) -> str:
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return " ".join(sin_tildes.lower().split())


async def _validar_referencias(session: AsyncSession, datos: DatosPartida) -> None:
    if datos.objeto_prefijo is not None:
        objeto = await session.get(ObjetoGastoModel, datos.objeto_prefijo)
        if objeto is None or not objeto.activo:
            raise ClasificadorInvalido(
                f"No hay un objeto del gasto activo con el código {datos.objeto_prefijo}. "
                "Crealo primero o revisá el código de la partida."
            )
    if datos.sector_codigo is not None:
        sector = await session.get(SectorModel, datos.sector_codigo)
        if sector is None or not sector.activo:
            raise ClasificadorInvalido("El sector elegido no existe o no está activo.")


def _como_dict(datos: DatosPartida) -> dict[str, Any]:
    return {k: (str(v) if v is not None else None) for k, v in asdict(datos).items()}


async def crear_partida(session: AsyncSession, actor: Actor, datos: DatosPartida) -> PartidaModel:
    if await session.get(PartidaModel, datos.codigo) is not None:
        raise Repetido(f"Ya existe la partida {datos.codigo}.")
    await _validar_referencias(session, datos)
    fila = PartidaModel(
        codigo=datos.codigo,
        descripcion=datos.descripcion,
        tipo=datos.tipo.value,
        objeto_prefijo=datos.objeto_prefijo,
        asignacion=datos.asignacion.value if datos.asignacion else None,
        sector_codigo=datos.sector_codigo,
        activo=True,
        origen="Alta manual",
        actualizado_en=ahora_utc(),
        actualizado_por=_firma(actor),
    )
    session.add(fila)
    registrar_evento(
        session, _evento(actor, "crear_partida", "partida", datos.codigo, _como_dict(datos))
    )
    await session.commit()
    return fila


async def modificar_partida(
    session: AsyncSession, actor: Actor, codigo: str, datos: DatosPartida
) -> PartidaModel:
    """Cambia descripción, asignación, sector y estado. El código no se cambia."""
    cod = normalizar_codigo_partida(codigo)
    fila = await session.get(PartidaModel, cod, with_for_update=True)
    if fila is None:
        raise NoExiste(cod)
    if datos.codigo != cod:
        raise ClasificadorInvalido("El código de una partida no se puede cambiar.")
    if datos.activo:
        await _validar_referencias(session, datos)
    anterior = {
        "descripcion": fila.descripcion,
        "asignacion": fila.asignacion,
        "sector_codigo": fila.sector_codigo,
        "activo": fila.activo,
    }
    nuevo = {
        "descripcion": datos.descripcion,
        "asignacion": datos.asignacion.value if datos.asignacion else None,
        "sector_codigo": datos.sector_codigo,
        "activo": datos.activo,
    }
    if anterior != nuevo:
        fila.descripcion = datos.descripcion
        fila.asignacion = datos.asignacion.value if datos.asignacion else None
        fila.sector_codigo = datos.sector_codigo
        fila.activo = datos.activo
        fila.actualizado_en, fila.actualizado_por = ahora_utc(), _firma(actor)
        registrar_evento(
            session,
            _evento(
                actor, "modificar_partida", "partida", cod, {"anterior": anterior, "nuevo": nuevo}
            ),
        )
    await session.commit()
    return fila
