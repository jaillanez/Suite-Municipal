"""Rubros en los que se inscribe un proveedor. La lista la arma el municipio desde Configuración."""

from __future__ import annotations


class RubroInvalido(ValueError):
    pass


LARGO_NOMBRE_RUBRO = 120


def validar_nombre_rubro(nombre: str) -> str:
    limpio = " ".join(nombre.split())
    if len(limpio) < 3:
        raise RubroInvalido("El nombre del rubro debe tener al menos 3 caracteres.")
    if len(limpio) > LARGO_NOMBRE_RUBRO:
        raise RubroInvalido(
            f"El nombre del rubro no puede superar {LARGO_NOMBRE_RUBRO} caracteres."
        )
    return limpio
