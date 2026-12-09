"""Tablas del esquema `identidad`: usuarios de 1908, intentos fallidos y usuarios de prueba."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, DateTime, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base

ESQUEMA = "identidad"
TS = DateTime(timezone=True)


class UsuarioModel(Base):
    """Una persona que puede (o pudo) entrar a 1908. La contraseña NO está acá: es la de Riva+.

    Se crea al primer ingreso o antes, cuando un administrador la agrega por DNI para darle roles.
    """

    __tablename__ = "usuario"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    dni: Mapped[str] = mapped_column(String(9), unique=True)
    # Id de la persona en Riva+ (o "prueba:<dni>"). Vacío hasta el primer ingreso.
    id_externo: Mapped[str | None] = mapped_column(String(80), unique=True)
    nombre: Mapped[str] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(254))
    email_verificado: Mapped[bool] = mapped_column(Boolean)
    roles: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    activo: Mapped[bool] = mapped_column(Boolean)
    creado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))
    ultimo_ingreso: Mapped[datetime | None] = mapped_column(TS)


class IntentoFallidoModel(Base):
    """Ingreso rechazado. Guarda el sha256 del DNI, nunca el DNI."""

    __tablename__ = "intento_fallido"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    dni_hash: Mapped[str] = mapped_column(String(64), index=True)
    ocurrido_en: Mapped[datetime] = mapped_column(TS)


class UsuarioPruebaModel(Base):
    """Usuarios FICTICIOS para desarrollo y el servidor de pruebas (DNI 99xxxxxx).

    Solo se usan con MUNICIPAL_USUARIOS_PRUEBA=true. La clave se guarda con scrypt.
    """

    __tablename__ = "usuario_prueba"
    __table_args__ = {"schema": ESQUEMA}

    dni: Mapped[str] = mapped_column(String(9), primary_key=True)
    clave_hash: Mapped[str] = mapped_column(String(200))
    nombre: Mapped[str] = mapped_column(String(80))
    apellido: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254))
