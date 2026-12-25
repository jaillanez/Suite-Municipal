"""Padrón comercial: búsqueda, ficha, edición, notas y fotos.

Lo operan los integrantes de Comercio; las oficinas de consulta lo miran. Un inspector no entra
acá: lleva en su celular solo lo que necesita (ver ``inspector.paquete``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Float, Select, case, func, literal, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.habilitaciones.application.servicio import (
    NoExiste,
    Repetido,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.habilitaciones.domain import padron as reglas
from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida, tipo_por_contenido
from municipal.modules.habilitaciones.domain.texto import normalizar
from municipal.modules.habilitaciones.infrastructure.models import (
    CambioPadronModel,
    FotoPadronModel,
    HabilitacionModel,
    NotaPadronModel,
    PadronModel,
    RelevamientoModel,
    SolicitudModel,
)
from municipal.shared.domain.tiempo import ahora_utc

POR_PAGINA = 10
UMBRAL = 0.4  # parecido mínimo de una palabra (tolera errores de tipeo)
FOTO_MAX_BYTES = 6 * 1024 * 1024
FOTOS = ("image/jpeg", "image/png", "image/webp")


@dataclass(frozen=True, slots=True)
class Filtros:
    q: str = ""
    rubro: str = ""
    localidad: str = ""
    revisar_domicilio: bool = False
    investigado: bool | None = None
    posibles: bool | None = None


@dataclass(frozen=True, slots=True)
class Totales:
    todos: int
    investigados: int
    revisar_domicilio: int
    posibles: int


@dataclass(frozen=True, slots=True)
class PaginaPadron:
    comercios: list[PadronModel]
    total: int
    totales: Totales


@dataclass(frozen=True, slots=True)
class FichaPadron:
    comercio: PadronModel
    notas: list[NotaPadronModel]
    fotos: list[FotoPadronModel]
    cambios: list[CambioPadronModel]
    habilitaciones: list[HabilitacionModel]
    solicitudes: list[SolicitudModel]
    visitas: list[tuple[RelevamientoModel, str]]


def domicilio_de(c: PadronModel) -> str:
    return c.domicilio_encontrado or c.domicilio_declarado


def nombre_de(c: PadronModel) -> str:
    return reglas.nombre_visible(c.nombre_fantasia, c.razon_social, c.nombre_titular)


def _texto_busqueda(c: PadronModel) -> str:
    return reglas.texto_busqueda(
        [
            c.razon_social,
            c.nombre_fantasia,
            c.nombre_titular,
            c.inscripcion_visible,
            c.cuit,
            c.rubro,
        ],
        domicilio_de(c),
    )


async def buscando(
    session: AsyncSession, consulta: Select[tuple[PadronModel]], q: str
) -> Select[tuple[PadronModel]]:
    """Un solo campo. La inscripción o el CUIT exactos van primero; el resto, por parecido."""
    crudo = " ".join(q.split())
    limpio = normalizar(crudo)
    numeros = "".join(ch for ch in crudo if ch.isdigit())
    if len(limpio) < 3 and not crudo.isdigit():
        raise HabilitacionInvalida("Escribí al menos tres letras.")
    await session.execute(text(f"SET LOCAL pg_trgm.word_similarity_threshold = {UMBRAL}"))
    exacto = or_(
        PadronModel.inscripcion == crudo,
        (PadronModel.cuit == numeros) & (literal(len(numeros)) == 11),
    )
    parecido = func.word_similarity(limpio, PadronModel.busqueda, type_=Float)
    return consulta.where(or_(exacto, literal(limpio).op("<%")(PadronModel.busqueda))).order_by(
        case((exacto, 0), else_=1), parecido.desc(), PadronModel.posible_nuevo, PadronModel.id
    )


async def listar(
    session: AsyncSession, alcance: Alcance, filtros: Filtros, pagina: int
) -> PaginaPadron:
    await exigir_ve(session, alcance)
    consulta = select(PadronModel)
    if filtros.rubro:
        consulta = consulta.where(PadronModel.rubro == filtros.rubro)
    if filtros.localidad:
        consulta = consulta.where(PadronModel.localidad == filtros.localidad)
    if filtros.revisar_domicilio:
        consulta = consulta.where(PadronModel.revisar_domicilio)
    if filtros.investigado is not None:
        consulta = consulta.where(PadronModel.investigado.is_(filtros.investigado))
    if filtros.posibles is not None:
        consulta = consulta.where(PadronModel.posible_nuevo.is_(filtros.posibles))
    if filtros.q.strip():
        consulta = await buscando(session, consulta, filtros.q)
    else:
        consulta = consulta.order_by(
            func.lower(
                func.coalesce(
                    func.nullif(PadronModel.nombre_fantasia, ""),
                    func.nullif(PadronModel.razon_social, ""),
                    PadronModel.nombre_titular,
                )
            ),
            PadronModel.id,
        )
    total = (
        await session.scalar(select(func.count()).select_from(consulta.order_by(None).subquery()))
        or 0
    )
    filas = await session.scalars(consulta.limit(POR_PAGINA).offset((pagina - 1) * POR_PAGINA))
    return PaginaPadron(list(filas), total, await totales(session))


async def totales(session: AsyncSession) -> Totales:
    fila = (
        await session.execute(
            select(
                func.count(),
                func.count(case((PadronModel.investigado, 1))),
                func.count(case((PadronModel.revisar_domicilio, 1))),
                func.count(case((PadronModel.posible_nuevo, 1))),
            )
        )
    ).one()
    return Totales(*fila)


async def opciones(session: AsyncSession, alcance: Alcance) -> tuple[list[str], list[str]]:
    await exigir_ve(session, alcance)
    rubros = await session.scalars(
        select(PadronModel.rubro).where(PadronModel.rubro != "").distinct()
    )
    localidades = await session.scalars(
        select(PadronModel.localidad).where(PadronModel.localidad != "").distinct()
    )
    return sorted(rubros, key=str.lower), sorted(localidades, key=str.lower)


async def _comercio(
    session: AsyncSession, id_padron: uuid.UUID, *, bloquear: bool = False
) -> PadronModel:
    c = await session.get(PadronModel, id_padron, with_for_update=bloquear or None)
    if c is None:
        raise NoExiste("Ese comercio no está en el padrón.")
    return c


async def ficha(session: AsyncSession, alcance: Alcance, id_padron: uuid.UUID) -> FichaPadron:
    from municipal.modules.habilitaciones.infrastructure.models import InspectorModel

    await exigir_ve(session, alcance)
    c = await _comercio(session, id_padron)
    notas = await session.scalars(
        select(NotaPadronModel)
        .where(NotaPadronModel.padron_id == c.id)
        .order_by(NotaPadronModel.fecha.desc())
    )
    fotos = await session.scalars(
        select(FotoPadronModel)
        .where(FotoPadronModel.padron_id == c.id, FotoPadronModel.quitada_en.is_(None))
        .order_by(FotoPadronModel.fecha)
    )
    cambios = await session.scalars(
        select(CambioPadronModel)
        .where(CambioPadronModel.padron_id == c.id)
        .order_by(CambioPadronModel.fecha.desc())
        .limit(200)
    )
    habilitaciones = await session.scalars(
        select(HabilitacionModel)
        .where(HabilitacionModel.padron_id == c.id)
        .order_by(HabilitacionModel.creada_en.desc())
    )
    solicitudes = await session.scalars(
        select(SolicitudModel)
        .where(SolicitudModel.padron_id == c.id, SolicitudModel.unificada_en_id.is_(None))
        .order_by(SolicitudModel.presentada_en.desc())
    )
    visitas = await session.execute(
        select(RelevamientoModel, InspectorModel.nombre)
        .join(InspectorModel, InspectorModel.id == RelevamientoModel.inspector_id)
        .where(RelevamientoModel.padron_id == c.id)
        .order_by(RelevamientoModel.fecha_visita.desc())
    )
    return FichaPadron(
        c,
        list(notas),
        list(fotos),
        list(cambios),
        list(habilitaciones),
        list(solicitudes),
        [(r, n) for r, n in visitas],
    )


def _cambio(
    session: AsyncSession, alcance: Alcance, c: PadronModel, accion: str, detalle: str = ""
) -> None:
    session.add(
        CambioPadronModel(
            id=uuid.uuid4(),
            padron_id=c.id,
            accion=accion,
            detalle=detalle,
            por=_firma(alcance.actor),
            fecha=ahora_utc(),
        )
    )
    c.actualizado_en = ahora_utc()
    # Qué se tocó, sin los valores: puede haber CUIT o teléfonos.
    _evento(
        session,
        alcance.actor,
        "habilitaciones.padron",
        "padron",
        str(c.id),
        {"accion": accion, "detalle": detalle if accion == "edición" else ""},
    )


async def editar(
    session: AsyncSession,
    alcance: Alcance,
    id_padron: uuid.UUID,
    *,
    version: int,
    datos: dict[str, str],
    lat: float | None,
    lon: float | None,
) -> PadronModel:
    await exigir_opera(session, alcance)
    c = await _comercio(session, id_padron, bloquear=True)
    if c.version != version:
        raise Repetido("Otra persona cambió este comercio. Recargá la página y volvé a guardar.")
    limpios = reglas.limpiar_campos(datos)
    reglas.validar_punto(lat, lon)
    cambiados = [k for k, v in limpios.items() if getattr(c, k) != v]
    ubicacion = (c.lat, c.lon) != (lat, lon)
    if not cambiados and not ubicacion:
        return c
    for campo in cambiados:
        setattr(c, campo, limpios[campo])
    c.procedencia = {
        **c.procedencia,
        **{
            k: {"fuente": "edición municipal", "url": ""}
            for k in cambiados
            if k in reglas.INVESTIGADOS and limpios[k]
        },
    }
    c.lat, c.lon = lat, lon
    c.revisar_domicilio = reglas.domicilios_difieren(c.domicilio_declarado, c.domicilio_encontrado)
    c.busqueda = _texto_busqueda(c)
    c.version += 1
    nombres = [reglas.CAMPOS[k][0] for k in cambiados] + (["Ubicación"] if ubicacion else [])
    _cambio(session, alcance, c, "edición", ", ".join(nombres))
    await session.commit()
    return c


async def agregar_nota(
    session: AsyncSession, alcance: Alcance, id_padron: uuid.UUID, texto: str
) -> None:
    await exigir_opera(session, alcance)
    limpio = (texto or "").strip()
    if not limpio:
        raise HabilitacionInvalida("Escribí la nota.")
    if len(limpio) > 4000:
        raise HabilitacionInvalida("La nota es demasiado larga (máximo 4.000 caracteres).")
    c = await _comercio(session, id_padron, bloquear=True)
    session.add(
        NotaPadronModel(
            id=uuid.uuid4(),
            padron_id=c.id,
            texto=limpio,
            por=_firma(alcance.actor),
            fecha=ahora_utc(),
        )
    )
    _cambio(session, alcance, c, "nota")
    await session.commit()


def validar_foto(contenido: bytes, maximo: int = FOTO_MAX_BYTES) -> str:
    if not contenido:
        raise HabilitacionInvalida("La foto está vacía.")
    if len(contenido) > maximo:
        raise HabilitacionInvalida(f"La foto supera {maximo // (1024 * 1024)} MB.")
    tipo = tipo_por_contenido(contenido)
    if tipo not in FOTOS:
        raise HabilitacionInvalida("La foto tiene que ser JPG, PNG o WebP.")
    return tipo


async def agregar_foto(
    session: AsyncSession, alcance: Alcance, id_padron: uuid.UUID, contenido: bytes
) -> None:
    await exigir_opera(session, alcance)
    tipo = validar_foto(contenido)
    c = await _comercio(session, id_padron, bloquear=True)
    session.add(
        FotoPadronModel(
            id=uuid.uuid4(),
            padron_id=c.id,
            tipo=tipo,
            contenido=contenido,
            quitada_por="",
            por=_firma(alcance.actor),
            fecha=ahora_utc(),
        )
    )
    _cambio(session, alcance, c, "foto agregada")
    await session.commit()


async def quitar_foto(
    session: AsyncSession, alcance: Alcance, id_padron: uuid.UUID, id_foto: uuid.UUID
) -> None:
    await exigir_opera(session, alcance)
    c = await _comercio(session, id_padron, bloquear=True)
    f = await session.get(FotoPadronModel, id_foto)
    if f is None or f.padron_id != c.id or f.quitada_en is not None:
        raise NoExiste("La foto no está en esta ficha.")
    f.quitada_en, f.quitada_por = ahora_utc(), _firma(alcance.actor)
    _cambio(session, alcance, c, "foto quitada")
    await session.commit()


async def foto(session: AsyncSession, alcance: Alcance, id_foto: uuid.UUID) -> FotoPadronModel:
    await exigir_ve(session, alcance)
    f = await session.scalar(
        select(FotoPadronModel)
        .where(FotoPadronModel.id == id_foto, FotoPadronModel.quitada_en.is_(None))
        .options(undefer(FotoPadronModel.contenido))
    )
    if f is None:
        raise NoExiste("La foto no existe.")
    return f


async def vincular_solicitud(
    session: AsyncSession, alcance: Alcance, id_solicitud: uuid.UUID, id_padron: uuid.UUID | None
) -> None:
    """Une la solicitud (y su habilitación, si ya la tiene) con el comercio del padrón."""
    await exigir_opera(session, alcance)
    s = await session.get(SolicitudModel, id_solicitud, with_for_update=True)
    if s is None:
        raise NoExiste("La solicitud no existe.")
    if id_padron is not None:
        await _comercio(session, id_padron)
    if s.padron_id == id_padron:
        return
    anterior, s.padron_id = s.padron_id, id_padron
    h = await session.scalar(
        select(HabilitacionModel).where(HabilitacionModel.solicitud_id == s.id).with_for_update()
    )
    if h is not None:
        h.padron_id = id_padron
    _evento(
        session,
        alcance.actor,
        "habilitaciones.solicitud_vinculada",
        "solicitud",
        str(s.id),
        {"anterior": str(anterior or ""), "padron": str(id_padron or "")},
    )
    await session.commit()


async def comercio_vinculado(
    session: AsyncSession, id_padron: uuid.UUID | None
) -> PadronModel | None:
    return await session.get(PadronModel, id_padron) if id_padron else None
