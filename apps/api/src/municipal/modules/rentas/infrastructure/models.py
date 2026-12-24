"""Tablas del esquema `rentas`."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = {"schema": "rentas"}


class ConfiguracionModel(Base):
    __tablename__ = "configuracion"
    __table_args__ = ESQUEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    oficina_rentas: Mapped[str] = mapped_column(String(12))
    oficinas_consulta: Mapped[list[str]] = mapped_column(ARRAY(String(12)))
    redondeo: Mapped[str] = mapped_column(String(10))
    orden_baldio: Mapped[str] = mapped_column(String(15))
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class NormaModel(Base):
    __tablename__ = "norma"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    numero: Mapped[str] = mapped_column(String(40))
    fecha_sancion: Mapped[date | None] = mapped_column(Date)
    vigente_desde: Mapped[date] = mapped_column(Date, unique=True)
    confirmada: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ConceptoModel(Base):
    __tablename__ = "concepto"
    __table_args__ = ESQUEMA

    codigo: Mapped[str] = mapped_column(String(60), primary_key=True)
    grupo: Mapped[str] = mapped_column(String(20))
    nombre: Mapped[str] = mapped_column(String(250))
    tipo: Mapped[str] = mapped_column(String(10))
    multiplicadores: Mapped[str] = mapped_column(String(200))
    nota: Mapped[str] = mapped_column(Text)
    orden: Mapped[int] = mapped_column(Integer)


class ValorModel(Base):
    __tablename__ = "valor"
    __table_args__ = ESQUEMA

    norma_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rentas.norma.id", ondelete="CASCADE"), primary_key=True
    )
    concepto_codigo: Mapped[str] = mapped_column(
        ForeignKey("rentas.concepto.codigo"), primary_key=True
    )
    valor: Mapped[Decimal] = mapped_column(Importe)
    articulo: Mapped[str] = mapped_column(String(20))
