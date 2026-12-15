"""Carga de necesidades del presupuesto desde una planilla (CSV), con las mismas reglas que la app.

Sirve para pasar a 1908 un relevamiento que un sector entregó en papel. Cada renglón queda como
una necesidad en BORRADOR del sector indicado: el sector la revisa, la completa y la envía a
Hacienda desde la pantalla, como cualquier otra.

Columnas del CSV: ``descripcion, tipo, rubro, unidad, importe`` (``hoja`` es opcional y solo
ayuda a ubicar el renglón en el papel). Cada renglón se carga como cantidad 1, frecuencia
«Única» y costo unitario = importe. Tipo, rubro y unidad tienen que existir en la configuración.

Uso:

    # Ensayo: valida todo y muestra qué cargaría. No guarda nada.
    python -m municipal.pase.necesidades --anio 2027 --sector SER --csv planilla.csv

    # Carga real (con autorización).
    python -m municipal.pase.necesidades --anio 2027 --sector SER --csv planilla.csv --aplicar

Un renglón cuya descripción ya existe en ese año y sector (sin anular) se saltea, así que volver
a correr la carga no duplica nada.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.identidad.domain.actor import Actor, Rol
from municipal.modules.presupuesto.application import necesidades
from municipal.modules.presupuesto.application.comun import Alcance, ejercicio_abierto
from municipal.modules.presupuesto.domain.reglas import (
    EstadoNecesidad,
    PresupuestoInvalido,
    Prioridad,
)
from municipal.modules.presupuesto.infrastructure.models import NecesidadModel

COLUMNAS = ("descripcion", "tipo", "rubro", "unidad", "importe")


@dataclass(frozen=True, slots=True)
class Renglon:
    numero: int
    hoja: str
    descripcion: str
    tipo: str
    rubro: str
    unidad: str
    importe: Decimal


def leer_csv(ruta: Path) -> list[Renglon]:
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        faltan = [c for c in COLUMNAS if c not in (lector.fieldnames or [])]
        if faltan:
            raise PresupuestoInvalido(f"Faltan columnas en la planilla: {', '.join(faltan)}.")
        renglones = []
        for numero, fila in enumerate(lector, start=2):
            try:
                importe = Decimal(fila["importe"].strip())
            except InvalidOperation as exc:
                raise PresupuestoInvalido(f"Renglón {numero}: el importe no es un número.") from exc
            if importe <= 0:
                raise PresupuestoInvalido(f"Renglón {numero}: el importe tiene que ser mayor a 0.")
            renglones.append(
                Renglon(
                    numero=numero,
                    hoja=(fila.get("hoja") or "").strip(),
                    descripcion=fila["descripcion"].strip(),
                    tipo=fila["tipo"].strip(),
                    rubro=fila["rubro"].strip(),
                    unidad=fila["unidad"].strip(),
                    importe=importe,
                )
            )
    return renglones


def datos_de(r: Renglon, sector: str, origen: str) -> necesidades.DatosNecesidad:
    nota = f"Cargada desde {origen}" + (f", hoja {r.hoja}" if r.hoja else "") + "."
    return necesidades.DatosNecesidad(
        sector=sector,
        dependencia="",
        programa="",
        tipo=r.tipo,
        rubro=r.rubro,
        descripcion=r.descripcion,
        fundamentacion="",
        unidad=r.unidad,
        cantidad=Decimal(1),
        frecuencia="Única",
        prioridad=Prioridad.MEDIA,
        costo_unitario=r.importe,
        costo_total_manual=None,
        motivo_costo_manual="",
        fuente_costo="",
        ubicacion="",
        observaciones=nota,
    )


async def _ya_cargada(session: AsyncSession, anio: int, sector: str, descripcion: str) -> bool:
    n = await session.scalar(
        select(func.count())
        .select_from(NecesidadModel)
        .where(
            NecesidadModel.anio == anio,
            NecesidadModel.sector_codigo == sector,
            NecesidadModel.estado != EstadoNecesidad.ANULADA,
            func.lower(NecesidadModel.descripcion) == descripcion.lower(),
        )
    )
    return bool(n)


async def cargar(
    session: AsyncSession,
    anio: int,
    sector: str,
    renglones: list[Renglon],
    origen: str,
    aplicar: bool,
    firma: str = "Carga desde planilla",
) -> dict[str, list[str]]:
    """Valida cada renglón con las reglas de la app y, si ``aplicar``, lo guarda."""
    await ejercicio_abierto(session, anio)
    actor = Actor(id="carga-planilla", nombre=firma, email="", roles=frozenset({Rol.PRESUPUESTO}))
    alcance = Alcance(actor=actor, hacienda=True)
    resultado: dict[str, list[str]] = {"cargadas": [], "salteadas": [], "errores": []}
    for r in renglones:
        etiqueta = f"renglón {r.numero}: {r.descripcion[:70]}"
        if await _ya_cargada(session, anio, sector, r.descripcion):
            resultado["salteadas"].append(etiqueta)
            continue
        datos = datos_de(r, sector, origen)
        try:
            if aplicar:
                await necesidades.crear(session, alcance, anio, datos)
            else:
                # Mismas validaciones que la app, sobre un registro que no se guarda.
                await necesidades._aplicar(session, NecesidadModel(), datos)  # noqa: SLF001
        except PresupuestoInvalido as exc:
            await session.rollback()
            resultado["errores"].append(f"{etiqueta} → {exc}")
            continue
        resultado["cargadas"].append(etiqueta)
    if not aplicar:
        await session.rollback()
    return resultado


async def _principal(a: argparse.Namespace) -> int:
    from municipal.shared.infrastructure.database import cerrar_engine, get_sessionmaker

    renglones = leer_csv(a.csv)
    total = sum((r.importe for r in renglones), Decimal(0))
    async with get_sessionmaker()() as session:
        res = await cargar(session, a.anio, a.sector, renglones, a.origen, a.aplicar)
    await cerrar_engine()
    modo = "CARGA REAL" if a.aplicar else "ENSAYO (no se guardó nada)"
    print(f"{modo} · ejercicio {a.anio} · sector {a.sector} · {len(renglones)} renglones")
    print(
        f"Total de la planilla: $ {total:,.2f}".replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
    )
    titulos = {
        "cargadas": "Cargadas" if a.aplicar else "Se cargarían",
        "salteadas": "Ya estaban (salteadas)",
        "errores": "Con errores",
    }
    for clave, titulo in titulos.items():
        print(f"\n{titulo}: {len(res[clave])}")
        for linea in res[clave]:
            print(f"  - {linea}")
    return 1 if res["errores"] else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m municipal.pase.necesidades")
    p.add_argument("--anio", type=int, required=True)
    p.add_argument("--sector", required=True, help="Código del sector, por ejemplo SER")
    p.add_argument("--csv", type=Path, required=True)
    p.add_argument("--origen", default="la planilla en papel del sector")
    p.add_argument("--aplicar", action="store_true", help="Guardar (sin esto, es un ensayo)")
    a = p.parse_args(argv)
    try:
        return asyncio.run(_principal(a))
    except PresupuestoInvalido as exc:
        print(f"No se pudo cargar: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
