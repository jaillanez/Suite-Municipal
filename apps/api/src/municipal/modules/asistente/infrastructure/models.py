"""Tablas del esquema `asistente` (asistente de IA de los expedientes)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ARRAY, Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base

ESQUEMA = "asistente"
TS = DateTime(timezone=True)


class ConfiguracionModel(Base):
    """Fila única (id = 1)."""

    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    activo: Mapped[bool] = mapped_column(Boolean)
    oficinas: Mapped[list[str]] = mapped_column(ARRAY(String(12)))  # vacío = todas
    tope_mensual_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    precio_entrada_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4))  # por millón
    precio_salida_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4))  # por millón
    dias_parado: Mapped[int | None] = mapped_column(Integer)
    # Mandar el texto de los PDF adjuntos (con datos personales ocultos). Arranca apagado.
    leer_adjuntos: Mapped[bool] = mapped_column(Boolean, default=False)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class SugerenciaModel(Base):
    __tablename__ = "sugerencia"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    expediente_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("expedientes.expediente.id")
    )
    tipo: Mapped[str] = mapped_column(String(12))
    oficina: Mapped[str | None] = mapped_column(String(12))
    usuario_id: Mapped[str] = mapped_column(String(200))
    usuario_nombre: Mapped[str] = mapped_column(String(120))
    instruccion: Mapped[str] = mapped_column(Text)
    caracteres_enviados: Mapped[int] = mapped_column(Integer)
    datos_ocultados: Mapped[int] = mapped_column(Integer)
    texto: Mapped[str] = mapped_column(Text)
    advertencias: Mapped[list[Any]] = mapped_column(JSONB)
    modelo: Mapped[str] = mapped_column(String(80))
    tokens_entrada: Mapped[int] = mapped_column(Integer)
    tokens_salida: Mapped[int] = mapped_column(Integer)
    costo_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    resultado: Mapped[str] = mapped_column(String(12))
    texto_final: Mapped[str | None] = mapped_column(Text)
    resuelta_en: Mapped[datetime | None] = mapped_column(TS)
    creada_en: Mapped[datetime] = mapped_column(TS)


class ModeloTextoModel(Base):
    """Texto sugerido para una actuación o un pase (ver migración 0028)."""

    __tablename__ = "modelo_texto"
    __table_args__ = {"schema": ESQUEMA}

    clave: Mapped[str] = mapped_column(String(30), primary_key=True)
    titulo: Mapped[str] = mapped_column(String(120))
    texto: Mapped[str] = mapped_column(Text)
    # «sugerido» (los textos en gris de siempre) o «nota» (biblioteca de modelos, migración 0045).
    uso: Mapped[str] = mapped_column(String(10), default="sugerido")
    formato: Mapped[str | None] = mapped_column(Text)
    # Cuándo se sugiere solo (modelos de nota): nota de inicio, tipo de trámite, oficina y palabras
    # del asunto. Vacío = no cuenta para elegirlo.
    inicio: Mapped[bool] = mapped_column(default=False)
    tipo_codigo: Mapped[str | None] = mapped_column(String(20))
    oficina_codigo: Mapped[str | None] = mapped_column(String(10))
    palabras: Mapped[str | None] = mapped_column(String(300))
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))
