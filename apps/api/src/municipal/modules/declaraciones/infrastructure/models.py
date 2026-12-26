"""Tablas del esquema `declaraciones`. El historial es append-only y los archivos no se borran:
el que se reemplaza queda como no vigente."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, deferred, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = "declaraciones"
TS = DateTime(timezone=True)
ID = UUID(as_uuid=True)


class EjercicioModel(Base):
    __tablename__ = "ejercicio"
    __table_args__ = {"schema": ESQUEMA}

    anio: Mapped[int] = mapped_column(Integer, primary_key=True)
    vence_el: Mapped[date] = mapped_column(Date)
    abierta: Mapped[bool] = mapped_column(Boolean)  # si se puede presentar por internet
    abre_el: Mapped[date] = mapped_column(Date)  # desde qué día, si está abierta
    iva_obligatoria: Mapped[bool] = mapped_column(Boolean)
    sin_iva: Mapped[bool] = mapped_column(Boolean)
    ultimo_numero: Mapped[int] = mapped_column(Integer)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class DeclaracionModel(Base):
    __tablename__ = "declaracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    ejercicio: Mapped[int] = mapped_column(ForeignKey(f"{ESQUEMA}.ejercicio.anio"))
    numero: Mapped[int | None] = mapped_column(Integer, nullable=True)  # al presentarla
    estado: Mapped[str] = mapped_column(String(12))
    origen: Mapped[str] = mapped_column(String(6))  # WEB | PAPEL
    rectifica_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{ESQUEMA}.declaracion.id"), nullable=True
    )
    cuit: Mapped[str] = mapped_column(String(11))
    nombre: Mapped[str] = mapped_column(String(200))
    comercio: Mapped[str] = mapped_column(String(200))
    domicilio: Mapped[str] = mapped_column(String(300))
    numero_comercio: Mapped[str] = mapped_column(String(20))
    actividad: Mapped[str] = mapped_column(String(20))
    situacion: Mapped[str] = mapped_column(String(12))
    # Vacío mientras el comercio no llegó a ese paso.
    importe: Mapped[Decimal | None] = mapped_column(Importe, nullable=True)
    ventas: Mapped[Decimal | None] = mapped_column(Importe, nullable=True)
    compras: Mapped[Decimal | None] = mapped_column(Importe, nullable=True)
    alumnos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aclaracion: Mapped[str] = mapped_column(String(1000))
    firmante: Mapped[str] = mapped_column(String(200))
    dni: Mapped[str] = mapped_column(String(8))
    caracter: Mapped[str] = mapped_column(String(15))
    correo: Mapped[str] = mapped_column(String(255))
    telefono: Mapped[str] = mapped_column(String(40))
    cuenta_id: Mapped[str] = mapped_column(String(64))  # la del portal; vacía si vino en papel
    presentada_el: Mapped[date | None] = mapped_column(Date, nullable=True)  # la primera vez
    fuera_de_termino: Mapped[bool] = mapped_column(Boolean)
    motivo: Mapped[str] = mapped_column(Text)  # de la observación o el rechazo: lo ve el comercio
    arca_resultado: Mapped[str] = mapped_column(String(12))  # '' | COINCIDE | NO_COINCIDE
    arca_detalle: Mapped[str] = mapped_column(String(1000))
    arca_por: Mapped[str] = mapped_column(String(120))
    arca_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    zona: Mapped[str] = mapped_column(String(1))
    categoria: Mapped[str] = mapped_column(String(40))  # la que quedó al aceptarla
    calculo: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    comercio_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rentas.comercio.id"), nullable=True
    )
    creada_en: Mapped[datetime] = mapped_column(TS)
    actualizada_en: Mapped[datetime] = mapped_column(TS)


class ArchivoModel(Base):
    __tablename__ = "archivo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    declaracion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{ESQUEMA}.declaracion.id"))
    papel: Mapped[str] = mapped_column(String(12))
    nombre: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(50))
    tamano: Mapped[int] = mapped_column(Integer)
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    vigente: Mapped[bool] = mapped_column(Boolean)
    subido_en: Mapped[datetime] = mapped_column(TS)
    subido_por: Mapped[str] = mapped_column(String(120))


class HistorialModel(Base):
    __tablename__ = "historial"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    declaracion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{ESQUEMA}.declaracion.id"))
    en: Mapped[datetime] = mapped_column(TS)
    por: Mapped[str] = mapped_column(String(120))
    que: Mapped[str] = mapped_column(String(200))
    detalle: Mapped[str] = mapped_column(Text)
