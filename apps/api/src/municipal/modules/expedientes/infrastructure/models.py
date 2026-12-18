from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, deferred, mapped_column

from municipal.shared.infrastructure.database import Base

ESQUEMA = "expedientes"
TS = DateTime(timezone=True)


class OficinaModel(Base):
    __tablename__ = "oficina"
    __table_args__ = {"schema": ESQUEMA}

    codigo: Mapped[str] = mapped_column(String(12), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    # Letra del número de expediente (sigla de la oficina). None: todavía no se cargó.
    letra: Mapped[str | None] = mapped_column(String(6), nullable=True)
    activa: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class IntegranteModel(Base):
    __tablename__ = "integrante"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    oficina_codigo: Mapped[str] = mapped_column(String(12), ForeignKey(f"{ESQUEMA}.oficina.codigo"))
    email: Mapped[str] = mapped_column(String(254))
    nombre: Mapped[str] = mapped_column(String(160))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class NumeradorModel(Base):
    """Último número de expediente dado por el sistema en cada año."""

    __tablename__ = "numerador"
    __table_args__ = {"schema": ESQUEMA}

    anio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ultimo: Mapped[int] = mapped_column(Integer)


class ExpedienteModel(Base):
    __tablename__ = "expediente"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    numero: Mapped[int] = mapped_column(Integer)
    letra: Mapped[str] = mapped_column(String(6))
    anio: Mapped[int] = mapped_column(Integer)
    # True: lo dio el sistema. False: número que ya traía del sistema anterior.
    numero_automatico: Mapped[bool] = mapped_column(Boolean, default=False)
    asunto: Mapped[str] = mapped_column(String(500))
    fecha_caratula: Mapped[date] = mapped_column(Date)
    oficina_iniciadora: Mapped[str] = mapped_column(String(12))
    oficina_actual: Mapped[str] = mapped_column(String(12))
    estado: Mapped[str] = mapped_column(String(12))
    fojas_iniciales: Mapped[int] = mapped_column(Integer)
    ultimo_folio: Mapped[int] = mapped_column(Integer)
    cantidad_actuaciones: Mapped[int] = mapped_column(Integer)
    # Tipo de trámite y flujo (versión con la que empezó) y paso en que está. Todo None: sin tipo.
    tipo_codigo: Mapped[str | None] = mapped_column(String(12), nullable=True)
    flujo_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    paso_actual: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Huella de la última actuación, para encadenar la siguiente (ver domain/integridad.py).
    ultima_huella: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Cuándo llegó a la oficina que lo tiene (carátula o recepción del pase): ahí empieza el plazo.
    llego_en: Mapped[datetime] = mapped_column(TS)
    archivado_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    # Reservado: solo Mesa de Entradas y las oficinas por las que pasó; la IA no lo procesa.
    reservado: Mapped[bool] = mapped_column(Boolean, default=False)
    reservado_motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    reservado_por: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reservado_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    # Expediente principal al que se agregó (estado «agregado»: no circula solo).
    agregado_a: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class ActuacionModel(Base):
    __tablename__ = "actuacion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    expediente_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.expediente.id")
    )
    orden: Mapped[int] = mapped_column(Integer)
    tipo: Mapped[str] = mapped_column(String(12))
    oficina_codigo: Mapped[str] = mapped_column(String(12))
    texto: Mapped[str] = mapped_column(Text)
    fojas: Mapped[int] = mapped_column(Integer)
    folio_desde: Mapped[int | None] = mapped_column(Integer)
    folio_hasta: Mapped[int | None] = mapped_column(Integer)
    autor_id: Mapped[str] = mapped_column(String(80))
    autor_nombre: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)
    huella: Mapped[str | None] = mapped_column(String(64), nullable=True)
    firmada: Mapped[bool] = mapped_column(Boolean, default=False)
    # Texto con formato (HTML armado por el sistema); None = sin formato.
    formato: Mapped[str | None] = mapped_column(Text, nullable=True)


class AdjuntoModel(Base):
    __tablename__ = "adjunto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    actuacion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.actuacion.id")
    )
    expediente_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    nombre_archivo: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(40))
    tamano: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # El contenido no se trae al listar: solo al descargar.
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    subido_en: Mapped[datetime] = mapped_column(TS)


class PaseModel(Base):
    __tablename__ = "pase"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    expediente_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.expediente.id")
    )
    actuacion_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    desde_oficina: Mapped[str] = mapped_column(String(12))
    hacia_oficina: Mapped[str] = mapped_column(String(12))
    enviado_en: Mapped[datetime] = mapped_column(TS)
    enviado_por: Mapped[str] = mapped_column(String(120))
    recibido_en: Mapped[datetime | None] = mapped_column(TS)
    recibido_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    # Expedientes con flujo: paso al que lleva el pase y si es una devolución a un paso anterior.
    paso_hacia: Mapped[int | None] = mapped_column(Integer, nullable=True)
    devolucion: Mapped[bool] = mapped_column(Boolean, default=False)


class VinculoModel(Base):
    """Dos expedientes relacionados: «vinculo» (solo informa) o «agregado» (el vinculado se une
    al principal). Quitarlo no borra la fila."""

    __tablename__ = "expediente_vinculo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    expediente_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.expediente.id")
    )
    vinculado_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.expediente.id")
    )
    clase: Mapped[str] = mapped_column(String(10))
    motivo: Mapped[str] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    quitado_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    quitado_por: Mapped[str | None] = mapped_column(String(120), nullable=True)
    motivo_quitado: Mapped[str | None] = mapped_column(Text, nullable=True)


class TipoTramiteModel(Base):
    __tablename__ = "tipo_tramite"
    __table_args__ = {"schema": ESQUEMA}

    codigo: Mapped[str] = mapped_column(String(12), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80))
    activo: Mapped[bool] = mapped_column(Boolean)
    # Años que se conserva después de archivado. None = sin definir.
    conservacion_anios: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class FlujoModel(Base):
    """Una versión del flujo de un tipo de trámite. Las versiones no se modifican: un cambio crea
    una versión nueva y los expedientes en trámite siguen con la suya."""

    __tablename__ = "flujo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tipo_codigo: Mapped[str] = mapped_column(
        String(12), ForeignKey(f"{ESQUEMA}.tipo_tramite.codigo")
    )
    version: Mapped[int] = mapped_column(Integer)
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))


class FlujoPasoModel(Base):
    __tablename__ = "flujo_paso"
    __table_args__ = {"schema": ESQUEMA}

    flujo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.flujo.id"), primary_key=True
    )
    orden: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    # None = la oficina que inicia el expediente.
    oficina_codigo: Mapped[str | None] = mapped_column(String(12), nullable=True)
    tarea: Mapped[str] = mapped_column(String(200))
    requisitos: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Días hábiles para hacer el paso. None = sin plazo.
    plazo_dias: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # inicio | paso | decision | fin, y dónde está dibujada la caja.
    clase: Mapped[str] = mapped_column(String(10), default="paso")
    pos_x: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pos_y: Mapped[int | None] = mapped_column(Integer, nullable=True)


class FlujoFlechaModel(Base):
    __tablename__ = "flujo_flecha"
    __table_args__ = {"schema": ESQUEMA}

    flujo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    desde: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    hacia: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    etiqueta: Mapped[str] = mapped_column(String(40), default="")


class ClaveFirmaModel(Base):
    """Clave de firma de cada persona (cifrada con scrypt)."""

    __tablename__ = "clave_firma"
    __table_args__ = {"schema": ESQUEMA}

    actor_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))
    clave: Mapped[str] = mapped_column(String(300))
    intentos_fallidos: Mapped[int] = mapped_column(Integer)
    bloqueada_hasta: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class MembreteLogoModel(Base):
    """Logo del membrete: «notas» o «decretos» (migración 0046). PNG ya normalizado."""

    __tablename__ = "membrete_logo"
    __table_args__ = {"schema": ESQUEMA}

    clave: Mapped[str] = mapped_column(String(10), primary_key=True)
    imagen: Mapped[bytes] = mapped_column(LargeBinary)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ConfiguracionModel(Base):
    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    firma_obligatoria: Mapped[bool] = mapped_column(Boolean)
    # Años que se conservan los expedientes sin tipo después de archivados. None = sin definir.
    conservacion_sin_tipo_anios: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))
