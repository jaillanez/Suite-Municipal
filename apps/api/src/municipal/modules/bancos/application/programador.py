"""Programador de la lectura diaria del correo de liquidaciones.

Corre dentro del proceso de la API (sin servicios extra): cada minuto se fija si ya pasó la hora
configurada y si hoy todavía no se leyó. Con varios procesos de la API no se lee dos veces: la
lectura toma un candado en la base y marca el día. Se prende con
``MUNICIPAL_CORREO_LECTURA_PROGRAMADA=true``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from municipal.modules.bancos.application import correo
from municipal.shared.infrastructure.database import get_sessionmaker

logger = logging.getLogger(__name__)

INTERVALO_SEGUNDOS = 60


async def una_vuelta() -> None:
    async with get_sessionmaker()() as session:
        await correo.lectura_programada(session)


async def correr() -> None:
    logger.info("Lectura programada del correo de liquidaciones: prendida")
    while True:
        try:
            await una_vuelta()
        except asyncio.CancelledError:
            raise
        except Exception:  # un error no debe apagar el programador; queda en el log
            logger.exception("Lectura programada del correo: error inesperado")
        await asyncio.sleep(INTERVALO_SEGUNDOS)


@contextlib.asynccontextmanager
async def en_marcha(prendido: bool):  # type: ignore[no-untyped-def]
    if not prendido:
        yield
        return
    tarea = asyncio.create_task(correr(), name="lectura-correo")
    try:
        yield
    finally:
        tarea.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await tarea
