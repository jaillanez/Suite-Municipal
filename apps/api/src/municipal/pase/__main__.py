"""Pase de datos desde suite-tarjeta a 1908.

Uso (ver docs/pase-suite-tarjeta.md):

    # Ensayo: copia, verifica y DESHACE todo al final (no guarda nada).
    python -m municipal.pase habilitaciones --origen "$ORIGEN_URL" --archivos /ruta/contenido

    # Pase real: igual, pero guarda (solo el día del pase y con autorización).
    python -m municipal.pase habilitaciones --origen "$ORIGEN_URL" --archivos ... --aplicar

    # Borrar de 1908 los datos de ejemplo que trajo el pase (sin --aplicar, solo cuenta).
    python -m municipal.pase quitar-ejemplos --aplicar

    # Volver atrás un lote ya guardado.
    python -m municipal.pase deshacer --lote <id> --aplicar

El destino es la base de 1908 de ``MUNICIPAL_DATABASE_MIGRATOR_URL`` (o ``--destino``).
``--origen`` tiene que ser una COPIA de la base de suite-tarjeta o, el día del pase, un usuario de
solo lectura. Nunca se escribe en el origen.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from municipal.pase import comun, ejemplos
from municipal.pase.habilitaciones import PaseHabilitaciones


def _destino_url(valor: str | None) -> str:
    if valor:
        return valor
    from municipal.config import get_settings

    return str(get_settings().database_migrator_url)


def _guardar_informe(
    salida: Path | None, nombre: str, texto: str, datos: dict[str, object]
) -> None:
    print(texto)
    if salida:
        salida.mkdir(parents=True, exist_ok=True)
        (salida / f"{nombre}.txt").write_text(texto + "\n", encoding="utf-8")
        (salida / f"{nombre}.json").write_text(
            json.dumps(datos, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="python -m municipal.pase")
    sub = p.add_subparsers(dest="comando", required=True)

    h = sub.add_parser("habilitaciones", help="Copiar Habilitaciones de comercio")
    h.add_argument("--origen", default=os.environ.get("PASE_ORIGEN_URL"), required=False)
    h.add_argument("--archivos", type=Path, required=True, help="Carpeta del volumen contenido")
    h.add_argument("--destino")
    h.add_argument("--enlace-dias", type=int, default=180)
    h.add_argument("--informe", type=Path, help="Carpeta donde dejar el informe")
    h.add_argument(
        "--sin-decretos",
        action="store_true",
        help="Dejar afuera las habilitaciones con decreto de suite-tarjeta, con su solicitud",
    )
    h.add_argument("--aplicar", action="store_true", help="Guardar (sin esto, es un ensayo)")

    d = sub.add_parser("deshacer", help="Borrar lo que trajo un lote")
    d.add_argument("--lote", type=uuid.UUID, required=True)
    d.add_argument("--destino")
    d.add_argument("--aplicar", action="store_true")

    q = sub.add_parser("quitar-ejemplos", help="Borrar los datos de ejemplo que trajo el pase")
    q.add_argument("--destino")
    q.add_argument("--aplicar", action="store_true")

    a = p.parse_args(argv)
    destino = comun.abrir_destino(_destino_url(a.destino))
    try:
        if a.comando == "deshacer":
            borradas = comun.deshacer(destino, a.lote)
            print(json.dumps(borradas, ensure_ascii=False, indent=2))
            return _terminar(destino, a.aplicar, ok=True)

        if a.comando == "quitar-ejemplos":
            print(json.dumps(ejemplos.quitar(destino), ensure_ascii=False, indent=2))
            return _terminar(destino, a.aplicar, ok=True)

        if not a.origen:
            p.error("Falta --origen (o la variable PASE_ORIGEN_URL).")
        if not a.archivos.is_dir():
            p.error(f"No existe la carpeta de archivos: {a.archivos}")
        origen = comun.abrir_origen(a.origen)
        try:
            lote = comun.Lote(destino, "habilitaciones", "suite-tarjeta")
            pase = PaseHabilitaciones(
                origen, destino, lote, a.archivos, a.enlace_dias, sin_decretos=a.sin_decretos
            )
            informe = pase.correr()
            lote.cerrar(
                informe,
                {
                    "restaurar_al_deshacer": pase.restaurar,
                    "soltar_al_deshacer": pase.comercio.soltar,
                },
            )
            ok = not informe.errores
            texto = informe.como_texto() + f"\n\nLote: {lote.id}"
            _guardar_informe(a.informe, "habilitaciones", texto, informe.como_dict())
            return _terminar(destino, a.aplicar and ok, ok=ok)
        finally:
            origen.close()
    except BaseException:
        destino.rollback()
        raise
    finally:
        destino.close()


def _terminar(destino: Any, guardar: bool, *, ok: bool) -> int:
    if guardar:
        destino.commit()
        print("\nGUARDADO en 1908.")
    else:
        destino.rollback()
        print(
            "\nEnsayo: no se guardó nada."
            if ok
            else "\nHubo errores: no se guardó nada. Revisar el informe."
        )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
