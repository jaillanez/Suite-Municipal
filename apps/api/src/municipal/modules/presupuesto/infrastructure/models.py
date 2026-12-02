from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = "presupuesto"
TS = DateTime(timezone=True)


class EjecucionHistoricaModel(Base):
    __tablename__ = "ejecucion_historica"
    __table_args__ = {"schema": ESQUEMA}

    partida_codigo: Mapped[str] = mapped_column(String(11), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, primary_key=True)
    credito_inicial: Mapped[Decimal] = mapped_column(Importe)
    credito_vigente: Mapped[Decimal] = mapped_column(Importe)
    devengado: Mapped[Decimal] = mapped_column(Importe)
    pagado: Mapped[Decimal] = mapped_column(Importe)
    origen: Mapped[str] = mapped_column(String(200))


class PartidaSectorModel(Base):
    __tablename__ = "partida_sector"
    __table_args__ = {"schema": ESQUEMA}

    partida_codigo: Mapped[str] = mapped_column(String(11), primary_key=True)
    sector_codigo: Mapped[str] = mapped_column(String(10), primary_key=True)


class ResponsableModel(Base):
    __tablename__ = "responsable"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    nombre: Mapped[str] = mapped_column(String(160))
    sector_codigo: Mapped[str] = mapped_column(String(10))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class CatalogoModel(Base):
    __tablename__ = "catalogo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    categoria: Mapped[str] = mapped_column(String(12))
    valor: Mapped[str] = mapped_column(String(120))
    tipo_padre: Mapped[str | None] = mapped_column(String(120))
    multiplicador: Mapped[Decimal | None] = mapped_column(Numeric(8, 2, asdecimal=True))
    orden: Mapped[int] = mapped_column(Integer)
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class EjercicioModel(Base):
    __tablename__ = "ejercicio"
    __table_args__ = {"schema": ESQUEMA}

    anio: Mapped[int] = mapped_column(Integer, primary_key=True)
    estado: Mapped[str] = mapped_column(String(12))
    pauta_porcentaje: Mapped[Decimal] = mapped_column(Numeric(7, 2, asdecimal=True))
    version: Mapped[int] = mapped_column(Integer)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class NecesidadModel(Base):
    __tablename__ = "necesidad"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, ForeignKey(f"{ESQUEMA}.ejercicio.anio"))
    sector_codigo: Mapped[str] = mapped_column(String(10))
    dependencia: Mapped[str] = mapped_column(String(240))
    programa: Mapped[str] = mapped_column(String(240))
    tipo: Mapped[str] = mapped_column(String(120))
    rubro: Mapped[str] = mapped_column(String(120))
    descripcion: Mapped[str] = mapped_column(Text)
    fundamentacion: Mapped[str] = mapped_column(Text)
    unidad: Mapped[str] = mapped_column(String(120))
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 2, asdecimal=True))
    frecuencia: Mapped[str] = mapped_column(String(120))
    multiplicador: Mapped[Decimal] = mapped_column(Numeric(8, 2, asdecimal=True))
    cantidad_anual: Mapped[Decimal] = mapped_column(Numeric(16, 2, asdecimal=True))
    prioridad: Mapped[str] = mapped_column(String(5))
    costo_unitario: Mapped[Decimal] = mapped_column(Importe)
    costo_total: Mapped[Decimal] = mapped_column(Importe)
    costo_total_manual: Mapped[bool] = mapped_column(Boolean)
    motivo_costo_manual: Mapped[str] = mapped_column(Text)
    fuente_costo: Mapped[str] = mapped_column(String(240))
    ubicacion: Mapped[str] = mapped_column(String(240))
    observaciones: Mapped[str] = mapped_column(Text)
    partida_codigo: Mapped[str | None] = mapped_column(String(11))
    estado: Mapped[str] = mapped_column(String(10))
    observacion_hacienda: Mapped[str] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ProyeccionSectorModel(Base):
    __tablename__ = "proyeccion_sector"
    __table_args__ = {"schema": ESQUEMA}

    anio: Mapped[int] = mapped_column(Integer, primary_key=True)
    sector_codigo: Mapped[str] = mapped_column(String(10), primary_key=True)
    estado: Mapped[str] = mapped_column(String(10))
    observacion_hacienda: Mapped[str] = mapped_column(Text)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ProyeccionLineaModel(Base):
    __tablename__ = "proyeccion_linea"
    __table_args__ = {"schema": ESQUEMA}

    anio: Mapped[int] = mapped_column(Integer, primary_key=True)
    sector_codigo: Mapped[str] = mapped_column(String(10), primary_key=True)
    partida_codigo: Mapped[str] = mapped_column(String(11), primary_key=True)
    metodo: Mapped[str] = mapped_column(String(10))
    monto_base: Mapped[Decimal] = mapped_column(Importe)
    justificacion: Mapped[str] = mapped_column(Text)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class CierreModel(Base):
    __tablename__ = "cierre"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer)
    accion: Mapped[str] = mapped_column(String(8))
    total: Mapped[Decimal] = mapped_column(Importe)
    consolidado: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ocurrido_en: Mapped[datetime] = mapped_column(TS)
    actor_id: Mapped[str] = mapped_column(String(120))
    actor_nombre: Mapped[str] = mapped_column(String(160))
