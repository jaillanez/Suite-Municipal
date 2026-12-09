"""Carga (o actualiza) los usuarios FICTICIOS de prueba, con DNI 99xxxxxx.

Uso:
    uv run python -m municipal.modules.identidad.usuarios_prueba            # claves de desarrollo
    python -m municipal.modules.identidad.usuarios_prueba --clave-env VAR
        (misma clave para todos, tomada de la variable de entorno VAR)

Usa la conexión del migrador (la aplicación no puede escribir esa tabla). Se puede repetir: no
duplica y no toca a los usuarios reales. Nunca corre con MUNICIPAL_ENVIRONMENT=prod. Para que el
ingreso los acepte, la API tiene que correr con MUNICIPAL_USUARIOS_PRUEBA=true.
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from dataclasses import dataclass

from sqlalchemy import create_engine, text

from municipal.config import get_settings
from municipal.modules.identidad.infrastructure.verificadores import hash_clave_prueba


@dataclass(frozen=True)
class UsuarioPrueba:
    dni: str
    usuario: str  # el nombre que tenía en Keycloak; ayuda a reconocerlo
    nombre: str
    apellido: str
    clave_desarrollo: str
    roles: tuple[str, ...]

    @property
    def email(self) -> str:
        return f"{self.usuario}@rivadavia.test"


# Los mismos usuarios de prueba que tenía el realm de Keycloak, con los mismos roles y correos
# (los datos de prueba reconocen a las personas por su correo).
USUARIOS: tuple[UsuarioPrueba, ...] = (
    UsuarioPrueba(
        "99000001",
        "admin.prueba",
        "Administración",
        "De Prueba",
        "Prueba-Admin-2026",
        (
            "administrador",
            "usuario",
            "registro_proveedores",
            "contabilidad",
            "presupuesto",
            "expedientes",
        ),
    ),
    UsuarioPrueba(
        "99000002", "usuario.prueba", "Usuario", "De Prueba", "Prueba-Usuario-2026", ("usuario",)
    ),
    UsuarioPrueba(
        "99000003",
        "revisor.prueba",
        "Revisora",
        "De Prueba",
        "Prueba-Revisor-2026",
        ("usuario", "registro_proveedores"),
    ),
    UsuarioPrueba(
        "99000004",
        "contador.prueba",
        "Contadora",
        "De Prueba",
        "Prueba-Contador-2026",
        ("usuario", "contabilidad"),
    ),
    UsuarioPrueba(
        "99000005",
        "hacienda.prueba",
        "Hacienda",
        "De Prueba",
        "Prueba-Hacienda-2026",
        ("usuario", "presupuesto"),
    ),
    UsuarioPrueba(
        "99000006", "sector.prueba", "Responsable", "De Sector", "Prueba-Sector-2026", ("usuario",)
    ),
    UsuarioPrueba(
        "99000007",
        "mesa.prueba",
        "Mesa de Entradas",
        "De Prueba",
        "Prueba-Mesa-2026",
        ("usuario", "expedientes"),
    ),
    UsuarioPrueba(
        "99000008", "compras.prueba", "Compras", "De Prueba", "Prueba-Compras-2026", ("usuario",)
    ),
    UsuarioPrueba("99000009", "sin.acceso", "Sin", "Acceso", "Prueba-SinAcceso-2026", ()),
)


def cargar(clave_unica: str | None = None) -> int:
    settings = get_settings()
    if settings.environment == "prod":
        raise SystemExit("No se cargan usuarios de prueba en producción.")
    engine = create_engine(str(settings.database_migrator_url))
    with engine.begin() as cx:
        for u in USUARIOS:
            cx.execute(
                text(
                    "INSERT INTO identidad.usuario_prueba "
                    "(dni, clave_hash, nombre, apellido, email) "
                    "VALUES (:dni, :h, :n, :a, :e) ON CONFLICT (dni) DO UPDATE SET "
                    "clave_hash = EXCLUDED.clave_hash, nombre = EXCLUDED.nombre, "
                    "apellido = EXCLUDED.apellido, email = EXCLUDED.email"
                ),
                {
                    "dni": u.dni,
                    "h": hash_clave_prueba(clave_unica or u.clave_desarrollo),
                    "n": u.nombre,
                    "a": u.apellido,
                    "e": u.email,
                },
            )
            # Roles de 1908: solo si el usuario de prueba todavía no existe (después se
            # administran desde Configuración → Usuarios).
            cx.execute(
                text(
                    "INSERT INTO identidad.usuario (id, dni, id_externo, nombre, email, "
                    "email_verificado, roles, activo, creado_en, actualizado_en, actualizado_por) "
                    "VALUES (:id, :dni, :ext, :nombre, :e, true, :roles, true, now(), now(), "
                    "'usuarios de prueba') ON CONFLICT (dni) DO NOTHING"
                ),
                {
                    "id": uuid.uuid7(),
                    "dni": u.dni,
                    "ext": f"prueba:{u.dni}",
                    "nombre": f"{u.nombre} {u.apellido}",
                    "e": u.email,
                    "roles": list(u.roles),
                },
            )
    engine.dispose()
    return len(USUARIOS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--clave-env", help="Variable de entorno con la clave para todos")
    args = parser.parse_args()
    clave = None
    if args.clave_env:
        clave = os.environ.get(args.clave_env, "")
        if len(clave) < 10:
            sys.exit(f"La variable {args.clave_env} falta o tiene menos de 10 caracteres.")
    print(f"Usuarios de prueba cargados: {cargar(clave)} (DNI 99000001 a 99000009).")


if __name__ == "__main__":
    main()
