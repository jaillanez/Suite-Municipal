from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base


class DocumentoRequeridoModel(Base):
    __tablename__ = "documento_requerido"
    __table_args__ = {"schema": "proveedores"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    descripcion: Mapped[str] = mapped_column(Text)
    obligatorio: Mapped[bool] = mapped_column(Boolean)
    exige_vencimiento: Mapped[bool] = mapped_column(Boolean)
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class RubroModel(Base):
    __tablename__ = "rubro"
    __table_args__ = {"schema": "proveedores"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ProveedorModel(Base):
    __tablename__ = "proveedor"
    __table_args__ = {"schema": "proveedores"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    cuit: Mapped[str] = mapped_column(String(11), unique=True)
    razon_social: Mapped[str] = mapped_column(String(200))
    nombre_fantasia: Mapped[str] = mapped_column(String(200))
    domicilio_fiscal: Mapped[str] = mapped_column(String(200))
    localidad: Mapped[str] = mapped_column(String(100))
    provincia: Mapped[str] = mapped_column(String(60))
    codigo_postal: Mapped[str] = mapped_column(String(8))
    telefono: Mapped[str] = mapped_column(String(30))
    email: Mapped[str] = mapped_column(String(200))
    condicion_iva: Mapped[str] = mapped_column(String(40))
    ingresos_brutos: Mapped[str] = mapped_column(String(30))
    estado: Mapped[str] = mapped_column(String(20))
    motivo_estado: Mapped[str] = mapped_column(Text)
    presentada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Enlace de seguimiento: se guarda solo el hash SHA-256 del token, nunca el token.
    enlace_hash: Mapped[str] = mapped_column(String(64), unique=True)
    enlace_vence_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProveedorRubroModel(Base):
    __tablename__ = "proveedor_rubro"
    __table_args__ = {"schema": "proveedores"}

    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id"), primary_key=True
    )
    rubro_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.rubro.id"), primary_key=True
    )


class ArchivoProveedorModel(Base):
    """Un papel presentado. Al reemplazarlo, el anterior queda como no vigente (historial)."""

    __tablename__ = "archivo"
    __table_args__ = {"schema": "proveedores"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    documento_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.documento_requerido.id")
    )
    nombre_archivo: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(40))
    tamano: Mapped[int] = mapped_column(Integer)
    contenido: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    vencimiento: Mapped[date | None] = mapped_column(Date, nullable=True)
    vigente: Mapped[bool] = mapped_column(Boolean)
    subido_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
