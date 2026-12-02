"""Quién está operando y qué puede hacer.

La identidad la emite el proveedor de identidad único (compartido con suite-tarjeta). Los roles de
suite-municipal son roles del cliente de esta suite: un rol de suite-tarjeta no da acceso acá.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Rol(StrEnum):
    ADMINISTRADOR = "administrador"
    USUARIO = "usuario"
    REVISOR_PROVEEDORES = "registro_proveedores"


class Permiso(StrEnum):
    INGRESAR = "ingresar"
    CONFIGURAR = "configurar"
    REVISAR_PROVEEDORES = "revisar_proveedores"


# Matriz de permisos por rol. Es la única fuente: la usan la API y el menú del frontend.
PERMISOS_POR_ROL: dict[Rol, frozenset[Permiso]] = {
    Rol.USUARIO: frozenset({Permiso.INGRESAR}),
    Rol.ADMINISTRADOR: frozenset({Permiso.INGRESAR, Permiso.CONFIGURAR}),
    # Revisa las inscripciones del registro de proveedores: inscribe, observa, rechaza, suspende.
    Rol.REVISOR_PROVEEDORES: frozenset({Permiso.INGRESAR, Permiso.REVISAR_PROVEEDORES}),
}


@dataclass(frozen=True, slots=True)
class Actor:
    id: str
    nombre: str
    email: str
    roles: frozenset[Rol]

    @property
    def permisos(self) -> frozenset[Permiso]:
        resultado: set[Permiso] = set()
        for rol in self.roles:
            resultado |= PERMISOS_POR_ROL[rol]
        return frozenset(resultado)

    def puede(self, permiso: Permiso) -> bool:
        return permiso in self.permisos


def roles_conocidos(nombres: list[str] | tuple[str, ...] | set[str]) -> frozenset[Rol]:
    """Filtra los roles que suite-municipal reconoce e ignora el resto."""
    validos = {r.value for r in Rol}
    return frozenset(Rol(n) for n in nombres if n in validos)
