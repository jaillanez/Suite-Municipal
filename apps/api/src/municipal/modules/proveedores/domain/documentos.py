"""Documentación que el municipio exige a los proveedores para inscribirse.

La lista no está fija en el código: la arma un administrador desde Configuración, porque depende
de la normativa del municipio y puede cambiar. Un documento no se borra (las inscripciones lo van a
referenciar); se desactiva.
"""

from __future__ import annotations

from dataclasses import dataclass


class DocumentoInvalido(ValueError):
    """Los datos del documento exigido no son válidos."""


LARGO_NOMBRE = 120
LARGO_DESCRIPCION = 500


@dataclass(frozen=True, slots=True)
class DatosDocumento:
    nombre: str
    descripcion: str
    obligatorio: bool
    exige_vencimiento: bool
    activo: bool

    @classmethod
    def validar(
        cls,
        nombre: str,
        descripcion: str,
        obligatorio: bool,
        exige_vencimiento: bool,
        activo: bool,
    ) -> DatosDocumento:
        nombre_limpio = " ".join(nombre.split())
        descripcion_limpia = descripcion.strip()
        if len(nombre_limpio) < 3:
            raise DocumentoInvalido("El nombre del documento debe tener al menos 3 caracteres.")
        if len(nombre_limpio) > LARGO_NOMBRE:
            raise DocumentoInvalido(f"El nombre no puede superar {LARGO_NOMBRE} caracteres.")
        if len(descripcion_limpia) > LARGO_DESCRIPCION:
            raise DocumentoInvalido(
                f"La descripción no puede superar {LARGO_DESCRIPCION} caracteres."
            )
        return cls(nombre_limpio, descripcion_limpia, obligatorio, exige_vencimiento, activo)
