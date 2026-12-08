"""Tablas del esquema `habilitaciones` (habilitación comercial, traída de suite-tarjeta).

Los historiales, las inspecciones y los decretos son append-only a nivel base (la app no los
modifica ni los borra). Los archivos se guardan en la base, como los de proveedores: no se sirven
por ninguna ruta pública.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    ARRAY,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, deferred, mapped_column

from municipal.shared.infrastructure.database import Base

ESQUEMA = "habilitaciones"
TS = DateTime(timezone=True)
ID = UUID(as_uuid=True)


def _fk(tabla: str) -> ForeignKey:
    return ForeignKey(f"{ESQUEMA}.{tabla}.id")


class ConfiguracionModel(Base):
    """Fila única (id = 1): quién opera y los plazos del circuito."""

    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    oficina_comercio: Mapped[str] = mapped_column(String(12))  # vacía hasta que un admin la elija
    oficinas_consulta: Mapped[list[str]] = mapped_column(ARRAY(String(12)))
    provisoria_dias: Mapped[int] = mapped_column(Integer)
    permite_prorroga: Mapped[bool] = mapped_column(Boolean)
    prorroga_dias: Mapped[int] = mapped_column(Integer)
    max_prorrogas: Mapped[int] = mapped_column(Integer)
    al_vencer_caduca: Mapped[bool] = mapped_column(Boolean)
    inspeccion_obligatoria: Mapped[bool] = mapped_column(Boolean)
    dias_subsanar: Mapped[int] = mapped_column(Integer)
    definitiva_vence: Mapped[bool] = mapped_column(Boolean)
    definitiva_vigencia_dias: Mapped[int] = mapped_column(Integer)
    aviso_previo_dias: Mapped[int] = mapped_column(Integer)
    plantilla_decreto: Mapped[str] = mapped_column(Text)
    plantilla_version: Mapped[int] = mapped_column(Integer)
    firmante: Mapped[str] = mapped_column(String(200))  # sugerido al registrar un decreto
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class CalleModel(Base):
    """Calles para elegir en el formulario (la calle no se escribe libre)."""

    __tablename__ = "calle"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))  # único sin distinguir mayúsculas
    activa: Mapped[bool] = mapped_column(Boolean)


class RubroModel(Base):
    __tablename__ = "rubro"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))  # único sin distinguir mayúsculas
    activo: Mapped[bool] = mapped_column(Boolean)


class RequisitoModel(Base):
    """Lo que pide un rubro además de lo general (avisa, no bloquea: decide el área)."""

    __tablename__ = "requisito"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    rubro_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("rubro"))
    texto: Mapped[str] = mapped_column(String(300))
    activo: Mapped[bool] = mapped_column(Boolean)


class DocumentoRequeridoModel(Base):
    """Papeles que se piden en el formulario público. Se desactivan, no se borran."""

    __tablename__ = "documento_requerido"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))  # único sin distinguir mayúsculas
    descripcion: Mapped[str] = mapped_column(String(300))
    obligatorio: Mapped[bool] = mapped_column(Boolean)
    activo: Mapped[bool] = mapped_column(Boolean)
    orden: Mapped[int] = mapped_column(Integer)


class CorrelativoModel(Base):
    """Número de solicitud por año."""

    __tablename__ = "correlativo"
    __table_args__ = {"schema": ESQUEMA}

    anio: Mapped[int] = mapped_column(Integer, primary_key=True)
    ultimo: Mapped[int] = mapped_column(Integer)


class SolicitudModel(Base):
    __tablename__ = "solicitud"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    estado: Mapped[str] = mapped_column(String(30))
    origen: Mapped[str] = mapped_column(String(10))  # WEB | MANUAL
    titular_nombre: Mapped[str] = mapped_column(String(120))
    titular_apellido: Mapped[str] = mapped_column(String(120))
    dni: Mapped[str] = mapped_column(String(10))
    razon_social: Mapped[str] = mapped_column(String(200))
    nombre_fantasia: Mapped[str] = mapped_column(String(200))
    calle: Mapped[str] = mapped_column(String(200))
    numero_puerta: Mapped[str] = mapped_column(String(20))
    nomenclatura_catastral: Mapped[str] = mapped_column(String(12))
    rubro: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str] = mapped_column(String(40))
    email: Mapped[str] = mapped_column(String(255))
    motivo: Mapped[str] = mapped_column(Text)  # qué falta / por qué se rechazó (lo ve el titular)
    tomada_por: Mapped[str] = mapped_column(String(120))
    tomada_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    enlace_hash: Mapped[str] = mapped_column(String(64), unique=True)
    enlace_vence_en: Mapped[datetime] = mapped_column(TS)
    presentada_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class ArchivoSolicitudModel(Base):
    __tablename__ = "solicitud_archivo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    solicitud_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("solicitud"))
    documento_id: Mapped[uuid.UUID | None] = mapped_column(
        ID, _fk("documento_requerido"), nullable=True
    )
    nombre_documento: Mapped[str] = mapped_column(String(200))
    nombre_archivo: Mapped[str] = mapped_column(String(160))
    tipo: Mapped[str] = mapped_column(String(60))
    tamano: Mapped[int] = mapped_column(Integer)
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    vigente: Mapped[bool] = mapped_column(Boolean)
    subido_en: Mapped[datetime] = mapped_column(TS)
    subido_por: Mapped[str] = mapped_column(String(120))


class HistorialSolicitudModel(Base):
    """Append-only: cada cambio de estado con quién, cuándo y por qué."""

    __tablename__ = "solicitud_historial"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    solicitud_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("solicitud"))
    estado_anterior: Mapped[str] = mapped_column(String(30))
    estado_nuevo: Mapped[str] = mapped_column(String(30))
    detalle: Mapped[str] = mapped_column(Text)
    por: Mapped[str] = mapped_column(String(120))
    fecha: Mapped[datetime] = mapped_column(TS)


class HabilitacionModel(Base):
    __tablename__ = "habilitacion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(20), unique=True)  # verificación pública
    estado: Mapped[str] = mapped_column(String(30))
    solicitud_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("solicitud"), unique=True)
    nombre: Mapped[str] = mapped_column(String(200))
    rubro: Mapped[str] = mapped_column(String(120))
    domicilio: Mapped[str] = mapped_column(String(240))
    provisoria_en: Mapped[date] = mapped_column(Date)
    definitiva_en: Mapped[date | None] = mapped_column(Date, nullable=True)
    vence_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    prorrogas_usadas: Mapped[int] = mapped_column(Integer)
    observaciones: Mapped[str] = mapped_column(Text)
    subsanar_hasta: Mapped[date | None] = mapped_column(Date, nullable=True)
    inspeccion_conforme: Mapped[bool] = mapped_column(Boolean)
    creada_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class InspeccionModel(Base):
    """Resultado de una inspección, cargado desde lo que trae el inspector. Append-only."""

    __tablename__ = "inspeccion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    habilitacion_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("habilitacion"))
    fecha: Mapped[date] = mapped_column(Date)
    inspector: Mapped[str] = mapped_column(String(120))
    conforme: Mapped[bool] = mapped_column(Boolean)
    observaciones: Mapped[str] = mapped_column(Text)
    acta_nombre: Mapped[str] = mapped_column(String(160))
    acta_tipo: Mapped[str] = mapped_column(String(60))
    acta: Mapped[bytes | None] = deferred(mapped_column(LargeBinary, nullable=True))
    registrada_por: Mapped[str] = mapped_column(String(120))
    registrada_en: Mapped[datetime] = mapped_column(TS)


class HistorialHabilitacionModel(Base):
    """Append-only."""

    __tablename__ = "habilitacion_historial"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    habilitacion_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("habilitacion"))
    estado_anterior: Mapped[str] = mapped_column(String(30))
    estado_nuevo: Mapped[str] = mapped_column(String(30))
    detalle: Mapped[str] = mapped_column(Text)
    por: Mapped[str] = mapped_column(String(120))
    fecha: Mapped[datetime] = mapped_column(TS)


class DecretoModel(Base):
    """El acto formal, con el número que le dio la Intendencia. Append-only: si estuvo mal, se
    registra otro que lo deja sin efecto y los dos quedan."""

    __tablename__ = "decreto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    habilitacion_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("habilitacion"))
    tipo: Mapped[str] = mapped_column(String(10))  # OTORGA | BAJA
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    firmante: Mapped[str] = mapped_column(String(200))
    texto: Mapped[str] = mapped_column(Text)
    plantilla_version: Mapped[int] = mapped_column(Integer)
    deja_sin_efecto_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("decreto"), nullable=True)
    registrado_por: Mapped[str] = mapped_column(String(120))
    registrado_en: Mapped[datetime] = mapped_column(TS)
