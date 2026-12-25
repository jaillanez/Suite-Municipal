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

    # Proveedor de identidad (OIDC). La API solo valida tokens; el login lo hace el frontend.
    oidc_issuer: str = "http://localhost:8080/realms/rivadavia"
    oidc_audience: str = "suite-municipal-api"
    # Cliente cuyos roles habilitan el acceso a suite-municipal (resource_access.<cliente>.roles).
    oidc_cliente_roles: str = "suite-municipal-web"
    # Si queda vacío se usa <issuer>/protocol/openid-connect/certs (ruta de Keycloak).
    oidc_jwks_url: str = ""

    @property
    def jwks_url(self) -> str:
        return self.oidc_jwks_url or f"{self.oidc_issuer}/protocol/openid-connect/certs"

    # Portal del comercio: sus cuentas son otro realm, sin relación con las del municipio.
    # Sin emisor, el portal está apagado.
    comercio_oidc_issuer: str = ""
    comercio_oidc_audience: str = "portal-comercio-api"
    comercio_oidc_jwks_url: str = ""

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
    # Sitio público de Comercio, cuando sus pedidos entran acá (va en el correo con el código).
    sitio_comercio_url: str = ""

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
    # Clave con la que Riva+ manda pedidos de inspección (reclamos). Vacía: nadie puede mandarlos.
    derivaciones_clave: SecretStr = SecretStr("")
    rentas_archivo_max_mb: int = 10  # tamaño máximo de cada documento de un contribuyente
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

    # Clave para cifrar los secretos que se cargan desde la aplicación (por ejemplo, la contraseña
    # del correo donde llegan las liquidaciones). Es una clave Fernet: se genera con
    # `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
    # Solo por variable de entorno; si se pierde, hay que volver a cargar esas contraseñas.
    cifrado_clave: SecretStr = SecretStr("")

    # Lectura del correo de liquidaciones a la hora configurada (Tesorería → Configuración).
    # Apagada por defecto: se enciende en el servidor con MUNICIPAL_CORREO_LECTURA_PROGRAMADA=true.
    correo_lectura_programada: bool = False
    correo_imap_timeout_segundos: float = 30.0

    @property
    def qr_flota_base(self) -> str:
        return (self.flota_qr_base_url or f"{self.web_url.rstrip('/')}/f").rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
