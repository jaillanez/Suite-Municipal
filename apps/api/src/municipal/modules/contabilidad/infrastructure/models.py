from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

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


class NumeradorAsientoModel(Base):
    __tablename__ = "numerador_asiento"
    __table_args__ = {"schema": ESQUEMA}

    ejercicio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ultimo: Mapped[int] = mapped_column(Integer)


class AsientoModel(Base):
    """Asiento del libro diario. No se modifica: se anula con un contraasiento."""

    __tablename__ = "asiento"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    ejercicio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    concepto: Mapped[str] = mapped_column(String(300))
    origen: Mapped[str] = mapped_column(String(20))
    movimiento_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bancos.movimiento.id")
    )
    anula_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.asiento.id")
    )
    cobro_tarjeta_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bancos.cobro_tarjeta.id")
    )
    rendicion_colector_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bancos.rendicion_colector.id")
    )
    parte_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bancos.parte.id")
    )
    total: Mapped[Decimal] = mapped_column(Importe)
    anulado: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo_anulacion: Mapped[str] = mapped_column(Text, default="")
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AsientoLineaModel(Base):
    __tablename__ = "asiento_linea"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.asiento.id")
    )
    orden: Mapped[int] = mapped_column(Integer)
    cuenta_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.cuenta.id")
    )
    partida_codigo: Mapped[str | None] = mapped_column(
        String(11), ForeignKey(f"{ESQUEMA}.partida.codigo")
    )
    debe: Mapped[Decimal] = mapped_column(Importe)
    haber: Mapped[Decimal] = mapped_column(Importe)
    detalle: Mapped[str] = mapped_column(String(200), default="")
