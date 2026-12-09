"""Ingreso con DNI y contraseña de Riva+: reglas y datos que no dependen de la infraestructura."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

_DNI = re.compile(r"^\d{7,9}$")
# Los usuarios de PRUEBA usan DNI que empiezan con 99 (no asignados por el RENAPER).
PREFIJO_DNI_PRUEBA = "99"


class IngresoInvalido(Exception):
    """DNI o contraseña incorrectos (no se dice cuál de los dos)."""


class IngresoLimitado(Exception):
    """Demasiados intentos fallidos para ese DNI: hay que esperar."""

    def __init__(self, segundos: int) -> None:
        super().__init__("Demasiados intentos. Esperá unos minutos y volvé a probar.")
        self.segundos = segundos


class IdentidadNoDisponible(Exception):
    """Riva+ no respondió o respondió algo inesperado."""


class UsuarioInactivo(Exception):
    """El usuario existe en 1908 pero un administrador le quitó el acceso."""


def normalizar_dni(texto: str) -> str:
    """Quita puntos y espacios. Lanza ValueError si no queda un DNI de 7 a 9 dígitos."""
    dni = re.sub(r"[\s.\-]", "", texto or "")
    if not _DNI.fullmatch(dni):
        raise ValueError("Ingresá el DNI sin letras, por ejemplo 20123456.")
    return dni


def es_dni_prueba(dni: str) -> bool:
    return dni.startswith(PREFIJO_DNI_PRUEBA) and len(dni) == 8


def enmascarar_dni(dni: str) -> str:
    """Para mostrar en pantallas de administración y auditoría: 20.***.456."""
    if len(dni) < 6:
        return "***"
    return f"{dni[:2]}.***.{dni[-3:]}"


@dataclass(frozen=True, slots=True)
class PersonaVerificada:
    """Lo que confirma Riva+ (o la tabla de prueba) cuando el DNI y la contraseña son correctos."""

    id_externo: str
    nombre: str
    apellido: str
    email: str
    email_verificado: bool

    @property
    def nombre_completo(self) -> str:
        return " ".join(p for p in (self.nombre.strip(), self.apellido.strip()) if p)


class VerificadorCredenciales(Protocol):
    async def verificar(self, dni: str, password: str) -> PersonaVerificada | None:
        """Devuelve la persona si los datos son correctos, None si no.

        Lanza IdentidadNoDisponible si no se pudo consultar, e IngresoLimitado si el
        verificador pide esperar.
        """
        ...
