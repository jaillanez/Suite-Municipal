"""Configuración de la aplicación.

Toda parametrización de infraestructura vive acá o en variables de entorno (prefijo
`MUNICIPAL_`). Los datos del municipio también son configuración: no se escriben
literalmente en otros módulos. Los secretos nunca tienen valor por defecto real.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MUNICIPAL_",
        env_file=API_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Aplicación
    app_name: str = "1908 — Sistema de Gestión Municipal de Rivadavia"
    environment: Literal["dev", "test", "staging", "prod"] = "dev"
    debug: bool = False

    # Municipio. El nombre y la provincia se administran desde Configuración (base de datos).
    municipio_timezone: str = "America/Argentina/San_Juan"

    # Ingreso: DNI y contraseña de Riva+ (una sola plataforma de usuarios). 1908 no guarda
    # contraseñas: se las pregunta a Riva+ por un endpoint firmado (Ed25519, RFC 9421). Los roles
    # de 1908 se asignan en 1908 (Configuración → Usuarios). Sin URL, el ingreso con Riva+ queda
    # apagado. La clave y la clave privada solo llegan por variables seguras.
    rivaplus_url: str = ""
    rivaplus_id_clave: str = "gestion-1908"
    rivaplus_api_key: SecretStr = SecretStr("")
    rivaplus_clave_privada: SecretStr = SecretStr("")  # Ed25519, 32 bytes en Base64
    rivaplus_timeout_segundos: float = 10.0
    rivaplus_recuperar_url: str = "https://rivaplus.rivadavia.gob.ar/recuperar"
    # Usuarios de PRUEBA (DNI 99xxxxxx, tabla identidad.usuario_prueba). Solo desarrollo y el
    # servidor de pruebas con datos DEMO; nunca en producción.
    usuarios_prueba: bool = False
    # DNI que siempre tienen el rol administrador (para el primer ingreso, antes de que exista
    # alguien que asigne roles desde la aplicación).
    administradores_dni: list[str] = []
    # Intentos fallidos admitidos por DNI dentro de la ventana, antes de esperar.
    ingreso_intentos: int = 5
    ingreso_ventana_minutos: int = 10

    # Sesión de 1908: tokens propios firmados con este secreto (32 caracteres o más).
    sesion_secreto: SecretStr = SecretStr("desarrollo-solo-local-no-usar-en-servidores-0000")
    sesion_minutos_token: int = 15  # el token se renueva solo; al renovar se releen los roles
    sesion_horas_maximo: int = 10  # después hay que volver a ingresar

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    # Base de datos. La app usa un rol sin permisos de DDL; Alembic usa el rol dueño del esquema.
    database_url: PostgresDsn = Field(
        default=PostgresDsn(
            "postgresql+psycopg://municipal_app:municipal_dev@localhost:5433/municipal"
        )
    )
    database_migrator_url: PostgresDsn = Field(
        default=PostgresDsn(
            "postgresql+psycopg://municipal_migrator:municipal_dev@localhost:5433/municipal"
        )
    )
    database_pool_size: int = 5

    # Frontend: base de los enlaces que se mandan por correo (seguimiento de proveedores).
    web_url: str = "http://localhost:3000"

    # Correo saliente. "desactivado" no manda nada (solo deja constancia en el log, sin el
    # destinatario). En desarrollo se usa "smtp" contra Mailpit, que no entrega nada afuera.
    # En producción se activa solo con autorización y credenciales por variables seguras.
    correo_modo: Literal["smtp", "desactivado"] = "desactivado"
    correo_remitente: str = "Municipalidad (desarrollo) <no-responder@rivadavia.test>"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_usuario: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_starttls: bool = False

    # Registro de proveedores.
    proveedores_enlace_dias: int = 60  # vigencia del enlace de seguimiento
    proveedores_archivo_max_mb: int = 5  # tamaño máximo de cada papel adjunto

    # Expedientes.
    expedientes_archivo_max_mb: int = 10  # tamaño máximo de cada archivo adjunto a una actuación

    # Flota.
    habilitaciones_enlace_dias: int = 180  # vigencia del enlace de seguimiento del titular
    habilitaciones_archivo_max_mb: int = 8  # tamaño máximo de cada papel (el de suite-tarjeta)
    flota_foto_max_mb: int = 10  # tamaño máximo de cada foto o documento de una unidad
    # Base de la dirección que lleva el QR pegado en cada unidad: <base>/<código>. Si queda vacía
    # se usa <web_url>/f. Una vez impresos los QR no debe cambiar.
    flota_qr_base_url: str = ""

    # Asistente de IA de los expedientes: servicio compatible con la API de OpenAI (DeepSeek, el
    # mismo que usa suite-tarjeta). Sin clave el asistente queda desactivado. La clave solo llega
    # por variable de entorno y nunca se registra.
    ia_api_key: SecretStr = SecretStr("")
    ia_base_url: str = "https://api.deepseek.com"
    ia_modelo: str = "deepseek-chat"
    ia_timeout_segundos: float = 60.0

    @property
    def qr_flota_base(self) -> str:
        return (self.flota_qr_base_url or f"{self.web_url.rstrip('/')}/f").rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
