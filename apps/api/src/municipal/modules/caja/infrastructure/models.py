from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = "caja"
TS = DateTime(timezone=True)


class NumeradorModel(Base):
    """Último número de recibo usado por año (tipo `recibo`)."""

    __tablename__ = "numerador"
    __table_args__ = {"schema": ESQUEMA}

    tipo: Mapped[str] = mapped_column(String(20), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ultimo: Mapped[int] = mapped_column(Integer)


class CajaModel(Base):
    """Puesto de cobro de Tesorería (por ejemplo, «Caja 1»). Lo carga Tesorería."""

    __tablename__ = "caja"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True)
    activa: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ConceptoModel(Base):
    """Lo que se cobra (por ejemplo, una tasa). Lo carga Tesorería; no viene en el código."""

    __tablename__ = "concepto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True)
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class SesionModel(Base):
    """Un día de caja: de la apertura al cierre con arqueo."""

    __tablename__ = "sesion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    caja_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.caja.id"))
    fecha: Mapped[date] = mapped_column(Date)
    fondo_inicial: Mapped[Decimal] = mapped_column(Importe)
    motivo_fondo: Mapped[str] = mapped_column(Text)  # si no es lo contado al cerrar la anterior
    abierta_por: Mapped[str] = mapped_column(String(120))
    abierta_en: Mapped[datetime] = mapped_column(TS)
    cerrada: Mapped[bool] = mapped_column(Boolean)
    efectivo_esperado: Mapped[Decimal | None] = mapped_column(Importe)
    efectivo_contado: Mapped[Decimal | None] = mapped_column(Importe)
    diferencia: Mapped[Decimal | None] = mapped_column(Importe)
    motivo_diferencia: Mapped[str] = mapped_column(Text)
    cerrada_por: Mapped[str | None] = mapped_column(String(120))
    cerrada_en: Mapped[datetime | None] = mapped_column(TS)


class DepositoModel(Base):
    """Efectivo y cheques de la caja depositados en una cuenta del municipio."""

    __tablename__ = "deposito"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    sesion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.sesion.id")
    )
    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id")
    )
    fecha: Mapped[date] = mapped_column(Date)
    comprobante: Mapped[str] = mapped_column(String(40))  # n.º de boleta de depósito
    efectivo: Mapped[Decimal] = mapped_column(Importe)
    cheques: Mapped[Decimal] = mapped_column(Importe)
    importe: Mapped[Decimal] = mapped_column(Importe)
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class CobroModel(Base):
    """Un cobro con su recibo."""

    __tablename__ = "cobro"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    sesion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.sesion.id")
    )
    caja_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.caja.id"))
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    contribuyente: Mapped[str] = mapped_column(String(200))
    documento: Mapped[str] = mapped_column(String(20))
    medio: Mapped[str] = mapped_column(String(20))
    cheque_banco: Mapped[str] = mapped_column(String(80))
    cheque_numero: Mapped[str] = mapped_column(String(30))
    importe: Mapped[Decimal] = mapped_column(Importe)
    deposito_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.deposito.id")
    )  # el depósito en que se llevó el cheque
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class LineaCobroModel(Base):
    __tablename__ = "cobro_linea"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    cobro_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.cobro.id")
    )
    orden: Mapped[int] = mapped_column(Integer)
    concepto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.concepto.id")
    )
    concepto_nombre: Mapped[str] = mapped_column(String(120))  # como estaba al cobrar
    detalle: Mapped[str] = mapped_column(String(200))
    importe: Mapped[Decimal] = mapped_column(Importe)
