"""Unifica desde el servidor solicitudes repetidas, por su código de seguimiento.

Es lo mismo que «Unificar repetidas» en la ficha de la solicitud: mismos controles, mismo historial
y mismo registro de eventos, y se separan desde ahí. No manda correos.

    # Dice qué haría, sin guardar nada.
    python -m municipal.modules.habilitaciones.unificar_codigos --por "Nombre" SOL-… SOL-… SOL-…

    # Lo guarda.
    python -m municipal.modules.habilitaciones.unificar_codigos --por "Nombre" --aplicar SOL-… …

Queda la que tiene más papeles y, si empatan, la última presentada; ``--queda`` elige otra. Escribe
solo números de solicitud y cantidades: nunca datos de las personas.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.habilitaciones.application import servicio, sitio, unificar
from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida
from municipal.modules.identidad.domain.actor import Actor, Rol
from municipal.shared.infrastructure.database import cerrar_engine, get_sessionmaker


async def correr(codigos: Sequence[str], queda: str | None, por: str, aplicar: bool) -> str:
    actor = Actor(id="servidor", nombre=por, email="", roles=frozenset({Rol.ADMINISTRADOR}))
    alcance = Alcance(actor, gestiona=False)
    async with get_sessionmaker()() as session:
        filas = []
        for codigo in dict.fromkeys(sitio.normalizar_codigo(c) for c in codigos):
            s = await servicio.por_enlace(session, codigo)
            filas.append((codigo, s, len(await servicio.archivos_vigentes(session, s.id))))
        if len({s.id for _, s, _ in filas}) != len(filas):
            raise HabilitacionInvalida("Esos códigos ya abren la misma solicitud.")
        if queda is None:
            codigo, principal, _ = max(filas, key=lambda f: (f[2], f[1].presentada_en))
        else:
            elegida = [f for f in filas if f[0] == sitio.normalizar_codigo(queda)]
            if not elegida:
                raise HabilitacionInvalida("--queda tiene que ser uno de los códigos.")
            codigo, principal, _ = elegida[0]
        await unificar.unificar(session, alcance, principal.id, [s.id for _, s, _ in filas])
        total = len(await servicio.archivos_vigentes(session, principal.id))
        if total != sum(n for _, _, n in filas):
            raise HabilitacionInvalida("Los papeles no dan igual: no se guardó nada.")
        for c, _, _ in filas:
            if (await servicio.por_enlace(session, c)).id != principal.id:
                raise HabilitacionInvalida("Un código no abre la que queda: no se guardó nada.")
        renglones = [
            f"{c}: solicitud {servicio.numero_solicitud(s)}, {n} papeles" for c, s, n in filas
        ]
        renglones.append(f"Queda {codigo} con {total} papeles. Los {len(filas)} códigos la abren.")
        if aplicar:
            await session.commit()
        else:
            await session.rollback()
    renglones.append("GUARDADO." if aplicar else "Solo se probó: no se guardó nada.")
    return "\n".join(renglones)


async def _main(a: argparse.Namespace) -> int:
    try:
        print(await correr(a.codigos, a.queda, a.por, a.aplicar))
    except servicio.EnlaceInvalido:
        print("No se unificó: un código no existe o venció.", file=sys.stderr)
        return 1
    except (servicio.NoExiste, HabilitacionInvalida) as exc:
        print(f"No se unificó: {exc}", file=sys.stderr)
        return 1
    finally:
        await cerrar_engine()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m municipal.modules.habilitaciones.unificar_codigos")
    p.add_argument("codigos", nargs="+", help="Códigos SOL-XXXX-XXXX")
    p.add_argument("--queda", help="El código de la que queda")
    p.add_argument("--por", required=True, help="Quién lo pide, como se ve en el historial")
    p.add_argument("--aplicar", action="store_true", help="Guardar (sin esto, solo prueba)")
    return asyncio.run(_main(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
