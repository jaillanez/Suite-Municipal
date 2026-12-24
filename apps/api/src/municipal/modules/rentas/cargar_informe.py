"""Sube un informe del sistema actual de Rentas desde el servidor.

Es la misma importación que la pantalla Rentas → Contribuyentes → Informes subidos: mismos controles
y mismo registro de eventos, y se borra desde ahí. Lee el Excel de la entrada estándar, así no queda
ninguna copia en el servidor:

    # Dice qué trae, sin guardar nada.
    python -m municipal.modules.rentas.cargar_informe --por "Nombre" < informe.xls

    # Lo sube. Si el archivo no trae la fecha (la cuenta corriente), va --fecha AAAA-MM-DD.
    python -m municipal.modules.rentas.cargar_informe --por "Nombre" --aplicar < informe.xls

Escribe solo el tipo, la fecha y las cantidades: nunca datos de las personas.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.identidad.domain.actor import Actor, Rol
from municipal.modules.rentas.application import informes
from municipal.modules.rentas.application.servicio import NoExiste, Repetido
from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.shared.domain.tiempo import formatear_fecha
from municipal.shared.infrastructure.database import cerrar_engine, get_sessionmaker


async def cargar(archivo: bytes, por: str, fecha: date | None, aplicar: bool) -> str:
    actor = Actor(id="servidor", nombre=por, email="", roles=frozenset({Rol.ADMINISTRADOR}))
    alcance = Alcance(actor, gestiona=False)
    async with get_sessionmaker()() as session:
        x = await informes.revisar(session, alcance, archivo)
        dia = x.fecha or fecha
        if dia is None:
            raise RentasInvalida("El archivo no dice de qué fecha es: indicala con --fecha.")
        if aplicar:
            await informes.subir(session, alcance, archivo, fecha or dia)
    return (
        f"{x.tipo.value} al {formatear_fecha(dia)}: {x.cantidad} renglones, {x.sin_leer} sin leer. "
        + ("SUBIDO." if aplicar else "Solo se revisó: no se guardó nada.")
    )


async def _correr(a: argparse.Namespace) -> int:
    try:
        print(await cargar(sys.stdin.buffer.read(), a.por, a.fecha, a.aplicar))
    except (NoExiste, Repetido, RentasInvalida) as exc:
        print(f"No se subió: {exc}", file=sys.stderr)
        return 1
    finally:
        await cerrar_engine()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m municipal.modules.rentas.cargar_informe")
    p.add_argument("--por", required=True, help="Quién lo sube, como se ve en la pantalla")
    p.add_argument("--fecha", type=date.fromisoformat, help="AAAA-MM-DD, si el archivo no la trae")
    p.add_argument("--aplicar", action="store_true", help="Guardar (sin esto, solo revisa)")
    return asyncio.run(_correr(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
