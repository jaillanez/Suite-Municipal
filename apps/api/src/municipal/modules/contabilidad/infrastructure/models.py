from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base

ESQUEMA = "contabilidad"


class SectorModel(Base):
    __tablename__ = "sector"
    __table_args__ = {"schema": ESQUEMA}

    codigo: Mapped[str] = mapped_column(String(10), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ObjetoGastoModel(Base):
    __tablename__ = "objeto_gasto"
    __table_args__ = {"schema": ESQUEMA}

    prefijo: Mapped[str] = mapped_column(String(5), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class PartidaModel(Base):
    __tablename__ = "partida"
    __table_args__ = {"schema": ESQUEMA}

    codigo: Mapped[str] = mapped_column(String(11), primary_key=True)
    descripcion: Mapped[str] = mapped_column(String(200))
    tipo: Mapped[str] = mapped_column(String(10))
    objeto_prefijo: Mapped[str | None] = mapped_column(
        String(5), ForeignKey(f"{ESQUEMA}.objeto_gasto.prefijo")
    )
    asignacion: Mapped[str | None] = mapped_column(String(12))
    sector_codigo: Mapped[str | None] = mapped_column(
        String(10), ForeignKey(f"{ESQUEMA}.sector.codigo")
    )
    activo: Mapped[bool] = mapped_column(Boolean)
    origen: Mapped[str] = mapped_column(String(200))
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class CuentaModel(Base):
    __tablename__ = "cuenta"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nombre: Mapped[str] = mapped_column(String(200))
    padre_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.cuenta.id")
    )
    imputable: Mapped[bool] = mapped_column(Boolean)
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))
