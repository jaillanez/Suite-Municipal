"""Callejero: las calles, cómo las escribe la gente y qué falta confirmar."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.habilitaciones.application.servicio import (
    NoExiste,
    Repetido,
    _guardar,
    _nombre,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.habilitaciones.domain.callejero import (
    Confianza,
    DireccionResuelta,
    id_de_variante,
    nombre_normalizado,
)
from municipal.modules.habilitaciones.domain.direcciones import SIN, analizar
from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida
from municipal.modules.habilitaciones.infrastructure.models import CalleModel, VarianteCalleModel
from municipal.shared.domain.tiempo import ahora_utc

POR_PAGINA = 30


@dataclass(frozen=True, slots=True)
class PaginaCalles:
    calles: list[CalleModel]
    total: int
    todas: int
    variantes: int
    por_confirmar: int


async def listar(session: AsyncSession, alcance: Alcance, q: str, pagina: int) -> PaginaCalles:
    await exigir_ve(session, alcance)
    consulta = select(CalleModel)
    if q.strip():
        patron = f"%{q.strip()}%"
        por_variante = select(VarianteCalleModel.calle_id).where(
            VarianteCalleModel.original.ilike(patron)
        )
        consulta = consulta.where(
            or_(
                CalleModel.nombre.ilike(patron),
                CalleModel.nombre_normalizado.ilike(patron),
                CalleModel.id.in_(por_variante),
            )
        )
    total = await session.scalar(select(func.count()).select_from(consulta.subquery())) or 0
    filas = await session.scalars(
        consulta.order_by(func.lower(CalleModel.nombre), CalleModel.cardinal)
        .limit(POR_PAGINA)
        .offset((pagina - 1) * POR_PAGINA)
    )
    pendiente = case((VarianteCalleModel.confirmada_por.is_(None), 1))
    variantes, por_confirmar = (
        await session.execute(select(func.count(), func.count(pendiente)))
    ).one()
    todas = await session.scalar(select(func.count()).select_from(CalleModel)) or 0
    return PaginaCalles(list(filas), total, todas, variantes, por_confirmar)


async def por_confirmar(
    session: AsyncSession, alcance: Alcance, limite: int = 50
) -> list[tuple[VarianteCalleModel, CalleModel]]:
    """Primero las que resuelven más direcciones."""
    await exigir_ve(session, alcance)
    filas = await session.execute(
        select(VarianteCalleModel, CalleModel)
        .join(CalleModel, CalleModel.id == VarianteCalleModel.calle_id)
        .where(VarianteCalleModel.confirmada_por.is_(None))
        .order_by(VarianteCalleModel.impacto.desc(), VarianteCalleModel.normalizada)
        .limit(limite)
    )
    return [(v, c) for v, c in filas]


async def ficha(
    session: AsyncSession, alcance: Alcance, id_calle: uuid.UUID
) -> tuple[CalleModel, list[VarianteCalleModel]]:
    await exigir_ve(session, alcance)
    calle = await session.get(CalleModel, id_calle)
    if calle is None:
        raise NoExiste("La calle no existe.")
    variantes = await session.scalars(
        select(VarianteCalleModel)
        .where(VarianteCalleModel.calle_id == id_calle)
        .order_by(VarianteCalleModel.normalizada)
    )
    return calle, list(variantes)


async def confirmar(
    session: AsyncSession, alcance: Alcance, id_variante: uuid.UUID
) -> VarianteCalleModel:
    await exigir_opera(session, alcance)
    v = await session.get(VarianteCalleModel, id_variante, with_for_update=True)
    if v is None:
        raise NoExiste("Esa forma de escribir la calle no existe.")
    if v.confirmada_por is None:
        v.confirmada_por = _firma(alcance.actor)
        v.confirmada_en = ahora_utc()
        _evento(
            session,
            alcance.actor,
            "habilitaciones.calle_variante_confirmada",
            "calle_variante",
            str(v.id),
            {"calle": str(v.calle_id), "texto": v.original},
        )
        await session.commit()
    return v


async def agregar_variante(
    session: AsyncSession, alcance: Alcance, id_calle: uuid.UUID, texto: str
) -> VarianteCalleModel:
    await exigir_opera(session, alcance)
    calle = await session.get(CalleModel, id_calle)
    if calle is None:
        raise NoExiste("La calle no existe.")
    limpio = _nombre(texto, 200)
    normalizada = nombre_normalizado(limpio)
    if not normalizada:
        raise HabilitacionInvalida("Escribí el nombre de la calle.")
    otra = await session.scalar(
        select(CalleModel)
        .join(VarianteCalleModel, VarianteCalleModel.calle_id == CalleModel.id)
        .where(VarianteCalleModel.normalizada == normalizada)
    )
    if otra is not None:
        raise Repetido(f"«{limpio}» ya está cargada en {otra.nombre}.")
    v = VarianteCalleModel(
        id=id_de_variante(normalizada),
        calle_id=id_calle,
        normalizada=normalizada,
        original=limpio,
        origen="MANUAL",
        confirmada_por=_firma(alcance.actor),
        confirmada_en=ahora_utc(),
        justificacion="",
        impacto=0,
        creada_en=ahora_utc(),
    )
    session.add(v)
    _evento(
        session,
        alcance.actor,
        "habilitaciones.calle_variante",
        "calle_variante",
        str(v.id),
        {"calle": str(id_calle), "texto": limpio},
    )
    await _guardar(session, f"«{limpio}» ya está cargada.")
    return v


async def resolver(session: AsyncSession, texto: str) -> DireccionResuelta:
    """Un domicilio escrito a mano, contra las calles conocidas."""
    d = analizar(texto or "")
    calle: CalleModel | None = None
    confianza = Confianza.SIN_RESOLVER
    if d.nombre_normalizado:
        # Con el cardinal pedido o, si la calle no está partida, sin cardinal.
        calle = await session.scalar(
            select(CalleModel)
            .where(
                CalleModel.nombre_normalizado == d.nombre_normalizado,
                CalleModel.cardinal.in_((d.cardinal, SIN)),
            )
            .order_by((CalleModel.cardinal == d.cardinal).desc(), CalleModel.nombre)
            .limit(1)
        )
        if calle is not None:
            confianza = Confianza.EXACTA
        else:
            calle = await session.scalar(
                select(CalleModel)
                .join(VarianteCalleModel, VarianteCalleModel.calle_id == CalleModel.id)
                .where(VarianteCalleModel.normalizada == d.nombre_normalizado)
            )
            if calle is not None:
                confianza = Confianza.VARIANTE
    return DireccionResuelta(
        calle_id=calle.id if calle else None,
        calle=calle.nombre if calle else "",
        cardinal=d.cardinal,
        numero=d.numero,
        confianza=confianza,
        texto=texto,
    )
