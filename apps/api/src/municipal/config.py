"""Configuración de la aplicación.

Toda parametrización de infraestructura vive acá o en variables de entorno (prefijo
`MUNICIPAL_`). Los datos del municipio también son configuración: no se escriben
literalmente en otros módulos. Los secretos nunca tienen valor por defecto real.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn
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
    app_name: str = "suite-municipal"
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
