"""Lectura y modificación de parámetros, con auditoría en la misma transacción."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.configuracion.domain.parametros import PARAMETROS, DefinicionParametro
from municipal.modules.configuracion.infrastructure.models import ParametroModel
from municipal.modules.identidad.domain.actor import Actor
from municipal.shared.domain.tiempo import ahora_utc


class ParametroInexistente(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class Parametro:
    definicion: DefinicionParametro
    valor: str
    actualizado_en: datetime
    actualizado_por: str


async def listar(session: AsyncSession, solo_publicos: bool = False) -> list[Parametro]:
    filas = (await session.execute(select(ParametroModel))).scalars().all()
    por_clave = {f.clave: f for f in filas}
    resultado = []
    for clave, definicion in PARAMETROS.items():
        fila = por_clave.get(clave)
        if fila is None or (solo_publicos and not definicion.publico):
            continue
        resultado.append(
            Parametro(definicion, fila.valor, fila.actualizado_en, fila.actualizado_por)
        )
    return resultado


async def modificar(session: AsyncSession, actor: Actor, clave: str, valor: str) -> Parametro:
    definicion = PARAMETROS.get(clave)
    if definicion is None:
        raise ParametroInexistente(clave)
    nuevo = definicion.validar(valor)
    fila = (
        await session.execute(
            select(ParametroModel).where(ParametroModel.clave == clave).with_for_update()
        )
    ).scalar_one_or_none()
    if fila is None:
        raise ParametroInexistente(clave)
    anterior = fila.valor
    if nuevo != anterior:
        momento = ahora_utc()
        fila.valor = nuevo
        fila.actualizado_en = momento
        fila.actualizado_por = actor.nombre or actor.id
        registrar_evento(
            session,
            EventoAuditoria(
                ocurrido_en=momento,
                actor_id=actor.id,
                accion="modificar_parametro",
                entidad="parametro",
                entidad_id=clave,
                datos={"anterior": anterior, "nuevo": nuevo, "actor_nombre": actor.nombre},
            ),
        )
    await session.commit()
    return Parametro(definicion, fila.valor, fila.actualizado_en, fila.actualizado_por)
