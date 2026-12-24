"""Tablas del esquema `rentas`."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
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
    dias_vencimiento: Mapped[int] = mapped_column(Integer)  # días para pagar una liquidación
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


class RubroOficinaModel(Base):
    """Oficina que liquida un rubro, además de la de Rentas."""

    __tablename__ = "rubro_oficina"
    __table_args__ = ESQUEMA

    grupo: Mapped[str] = mapped_column(String(20), primary_key=True)
    oficina_codigo: Mapped[str] = mapped_column(
        ForeignKey("expedientes.oficina.codigo"), primary_key=True
    )


class NumeradorModel(Base):
    __tablename__ = "numerador"
    __table_args__ = ESQUEMA

    anio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ultimo: Mapped[int] = mapped_column(Integer)


class LiquidacionModel(Base):
    """Lo que tiene que pagar una persona. No se corrige: se anula y se hace otra."""

    __tablename__ = "liquidacion"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    vence_el: Mapped[date] = mapped_column(Date)
    contribuyente: Mapped[str] = mapped_column(String(200))
    documento: Mapped[str] = mapped_column(String(20))
    objeto: Mapped[str] = mapped_column(String(10))  # inmueble, comercio o ninguno
    objeto_numero: Mapped[str] = mapped_column(String(20))
    referencia: Mapped[str] = mapped_column(String(200))
    importe: Mapped[Decimal] = mapped_column(Importe)
    normas: Mapped[str] = mapped_column(String(300))
    anulada: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulada_por: Mapped[str | None] = mapped_column(String(120))
    anulada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LiquidacionLineaModel(Base):
    """Un arancel, con el cálculo como quedó al emitir."""

    __tablename__ = "liquidacion_linea"
    __table_args__ = ESQUEMA

    liquidacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rentas.liquidacion.id"), primary_key=True
    )
    orden: Mapped[int] = mapped_column(Integer, primary_key=True)
    concepto_codigo: Mapped[str] = mapped_column(ForeignKey("rentas.concepto.codigo"))
    grupo: Mapped[str] = mapped_column(String(20))
    nombre: Mapped[str] = mapped_column(String(250))
    importe: Mapped[Decimal] = mapped_column(Importe)
    pasos: Mapped[list[dict[str, str | None]]] = mapped_column(JSONB)
