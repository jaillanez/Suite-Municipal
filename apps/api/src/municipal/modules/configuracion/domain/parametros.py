"""Datos fijos del municipio guardados en la base (configuracion.parametro).

La migración crea cada fila con su valor (Rivadavia, San Juan). El sistema es exclusivo de este
municipio, así que la aplicación solo los lee: no hay pantalla ni API para modificarlos.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DefinicionParametro:
    clave: str
    etiqueta: str
    ayuda: str
    largo_maximo: int
    publico: bool  # Se muestra en la página pública sin iniciar sesión.


PARAMETROS: dict[str, DefinicionParametro] = {
    d.clave: d
    for d in (
        DefinicionParametro(
            clave="municipio_nombre",
            etiqueta="Nombre del municipio",
            ayuda="Se muestra en la página pública, el encabezado y los documentos.",
            largo_maximo=120,
            publico=True,
        ),
        DefinicionParametro(
            clave="municipio_provincia",
            etiqueta="Provincia",
            ayuda="Se muestra junto al nombre del municipio.",
            largo_maximo=60,
            publico=True,
        ),
    )
}
