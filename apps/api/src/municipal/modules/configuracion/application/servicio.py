"""Lectura de los datos fijos del municipio."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.configuracion.domain.parametros import PARAMETROS, DefinicionParametro
from municipal.modules.configuracion.infrastructure.models import ParametroModel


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
