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
    CONTABILIDAD = "contabilidad"
    PRESUPUESTO = "presupuesto"
    EXPEDIENTES = "expedientes"
    ANTENAS = "antenas"


class Permiso(StrEnum):
    INGRESAR = "ingresar"
    CONFIGURAR = "configurar"
    REVISAR_PROVEEDORES = "revisar_proveedores"
    ADMINISTRAR_CONTABILIDAD = "administrar_contabilidad"
    ADMINISTRAR_PRESUPUESTO = "administrar_presupuesto"
    ADMINISTRAR_EXPEDIENTES = "administrar_expedientes"
    CONSULTAR_EXPEDIENTES = "consultar_expedientes"
    OPERAR_ANTENAS = "operar_antenas"


# Matriz de permisos por rol. Es la única fuente: la usan la API y el menú del frontend.
PERMISOS_POR_ROL: dict[Rol, frozenset[Permiso]] = {
    Rol.USUARIO: frozenset({Permiso.INGRESAR}),
    # El administrador además consulta todos los expedientes y su estado (solo lectura: no
    # actúa, no da pases ni registra carátulas si no integra la oficina o Mesa de Entradas).
    Rol.ADMINISTRADOR: frozenset(
        {Permiso.INGRESAR, Permiso.CONFIGURAR, Permiso.CONSULTAR_EXPEDIENTES}
    ),
    # Revisa las inscripciones del registro de proveedores: inscribe, observa, rechaza, suspende.
    Rol.REVISOR_PROVEEDORES: frozenset({Permiso.INGRESAR, Permiso.REVISAR_PROVEEDORES}),
    # Mantiene el plan de cuentas y los clasificadores presupuestarios. Consultarlos solo
    # requiere ingresar.
    Rol.CONTABILIDAD: frozenset({Permiso.INGRESAR, Permiso.ADMINISTRAR_CONTABILIDAD}),
    # Hacienda en la preparación del presupuesto: abre y cierra el ejercicio, revisa necesidades
    # y proyecciones de todos los sectores y administra responsables y catálogos. Los
    # responsables de sector no necesitan este rol: se habilitan desde la aplicación.
    Rol.PRESUPUESTO: frozenset({Permiso.INGRESAR, Permiso.ADMINISTRAR_PRESUPUESTO}),
    # Mesa de Entradas en expedientes: registra carátulas, administra oficinas e integrantes y
    # desarchiva. Actuar sobre un expediente (actuaciones, pases, recibir) no depende de este
    # rol sino de integrar la oficina que lo tiene, lo que se carga en la aplicación.
    Rol.EXPEDIENTES: frozenset(
        {Permiso.INGRESAR, Permiso.ADMINISTRAR_EXPEDIENTES, Permiso.CONSULTAR_EXPEDIENTES}
    ),
    # La empresa de afuera que inspecciona las antenas. A propósito NO lleva INGRESAR: entra solo a
    # Antenas y ninguna otra parte del sistema le responde.
    Rol.ANTENAS: frozenset({Permiso.OPERAR_ANTENAS}),
}


@dataclass(frozen=True, slots=True)
class Actor:
    id: str
    nombre: str
    email: str
    roles: frozenset[Rol]
    # El proveedor de identidad confirmó que el correo es de la persona. Hace falta para
    # reconocerla por su correo (por ejemplo, como responsable de un sector en el presupuesto).
    email_verificado: bool = False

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


@dataclass(frozen=True, slots=True)
class Cuenta:
    """Un comercio en el portal. No es un usuario del municipio: no tiene roles ni permisos, y su
    ingreso es otro. Solo existe con el correo confirmado."""

    id: str
    nombre: str
    correo: str
