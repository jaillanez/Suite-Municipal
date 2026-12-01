"""Tabla `auditoria.evento`. La migración agrega un trigger que impide UPDATE y DELETE."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base


class EventoModel(Base):
    __tablename__ = "evento"
    __table_args__ = (
        Index("ix_evento_entidad", "entidad", "entidad_id"),
        {"schema": "auditoria"},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    ocurrido_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    actor_id: Mapped[str] = mapped_column(String(120), index=True)
    accion: Mapped[str] = mapped_column(String(80))
    entidad: Mapped[str] = mapped_column(String(80))
    entidad_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    datos: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
