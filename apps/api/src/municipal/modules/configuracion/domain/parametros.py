"""Parámetros del sistema que se administran desde la pantalla de Configuración.

Cada parámetro se declara acá con su etiqueta y su validación. La migración crea la fila con su
valor inicial; la aplicación solo permite modificar valores, no crear ni borrar parámetros.
"""

from __future__ import annotations

from dataclasses import dataclass


class ValorInvalido(ValueError):
    """El valor no cumple la validación del parámetro."""


@dataclass(frozen=True, slots=True)
class DefinicionParametro:
    clave: str
    etiqueta: str
    ayuda: str
    largo_maximo: int
    publico: bool  # Se muestra en la página pública sin iniciar sesión.

    def validar(self, valor: str) -> str:
        limpio = " ".join(valor.split())
        if not limpio:
            raise ValorInvalido(f"{self.etiqueta}: el valor es obligatorio")
        if len(limpio) > self.largo_maximo:
            raise ValorInvalido(f"{self.etiqueta}: no puede superar {self.largo_maximo} caracteres")
        return limpio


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
