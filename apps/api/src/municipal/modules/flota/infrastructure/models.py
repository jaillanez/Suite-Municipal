"""Tablas del esquema `flota` (mantenimiento de vehículos, traído de suite-tarjeta).

`legajo` es append-only a nivel base (la app no puede modificar ni borrar). Las fotos se guardan
en la base (`evidencia.contenido`), como los adjuntos de expedientes: no se sirven por ninguna
ruta pública.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, deferred, mapped_column

from municipal.shared.infrastructure.database import Base

ESQUEMA = "flota"
TS = DateTime(timezone=True)
ID = UUID(as_uuid=True)


def _fk(tabla: str) -> ForeignKey:
    return ForeignKey(f"{ESQUEMA}.{tabla}.id")


class ConfiguracionModel(Base):
    """Fila única (id = 1): quién opera Flota y los parámetros del módulo."""

    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    oficina_flota: Mapped[str] = mapped_column(String(12))  # vacío hasta que un admin la elija
    oficinas_consulta: Mapped[list[str]] = mapped_column(ARRAY(String(12)))
    dias_aviso: Mapped[dict[str, int]] = mapped_column(JSONB)  # {tipo de documento: días}
    criticos: Mapped[list[str]] = mapped_column(ARRAY(String(30)))
    fuente_seguro: Mapped[bool] = mapped_column(Boolean)
    telefono_contacto: Mapped[str] = mapped_column(String(40))
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class CatalogoModel(Base):
    """Sedes, áreas y tipos de unidad (Flota → Configuración)."""

    __tablename__ = "catalogo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    clase: Mapped[str] = mapped_column(String(10))
    codigo: Mapped[str] = mapped_column(String(20))
    nombre: Mapped[str] = mapped_column(String(120))
    sigla: Mapped[str] = mapped_column(String(3))
    activo: Mapped[bool] = mapped_column(Boolean)
    orden: Mapped[int] = mapped_column(Integer)


class UnidadModel(Base):
    __tablename__ = "unidad"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    codigo_qr: Mapped[str] = mapped_column(String(16), unique=True)
    codigo: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    # Clave única del padrón. NULL solo mientras es borrador sin patente (o maquinaria).
    dominio: Mapped[str | None] = mapped_column(String(10), unique=True, nullable=True)
    estado: Mapped[str] = mapped_column(String(20))
    tipo: Mapped[str] = mapped_column(String(20))
    marca: Mapped[str] = mapped_column(String(120))
    modelo: Mapped[str] = mapped_column(String(120))
    anio: Mapped[int | None] = mapped_column(Integer, nullable=True)
    color: Mapped[str] = mapped_column(String(120))
    nro_motor: Mapped[str] = mapped_column(String(120))
    nro_chasis: Mapped[str] = mapped_column(String(120))
    titular: Mapped[str] = mapped_column(String(120))
    sede: Mapped[str] = mapped_column(String(120))
    area_asignada: Mapped[str] = mapped_column(String(120))
    criticidad: Mapped[str] = mapped_column(String(10))
    tipo_medidor: Mapped[str] = mapped_column(String(12))
    padre_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("unidad"), nullable=True)
    foto_principal_id: Mapped[uuid.UUID | None] = mapped_column(ID, nullable=True)
    creada_en: Mapped[datetime] = mapped_column(TS)


class ProcedenciaModel(Base):
    __tablename__ = "procedencia"
    __table_args__ = {"schema": ESQUEMA}

    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"), primary_key=True)
    campo: Mapped[str] = mapped_column(String(40), primary_key=True)
    origen: Mapped[str] = mapped_column(String(20))
    confianza: Mapped[int] = mapped_column(Integer)
    confirmado: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class EvidenciaModel(Base):
    """Foto o archivo (JPG, PNG, WebP o PDF) de una unidad. Privado: solo con permiso."""

    __tablename__ = "evidencia"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"))
    tipo: Mapped[str] = mapped_column(String(20))
    content_type: Mapped[str] = mapped_column(String(60))
    tamano: Mapped[int] = mapped_column(Integer)
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    fecha: Mapped[datetime] = mapped_column(TS)
    subida_por: Mapped[str] = mapped_column(String(120))


class DocumentoModel(Base):
    __tablename__ = "documento"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"))
    tipo: Mapped[str] = mapped_column(String(30))
    emisor: Mapped[str] = mapped_column(String(120))
    referencia: Mapped[str] = mapped_column(String(120))
    fecha_vencimiento: Mapped[date | None] = mapped_column(Date, nullable=True)
    evidencia_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("evidencia"), nullable=True)
    origen: Mapped[str] = mapped_column(String(20))
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))


class LecturaModel(Base):
    __tablename__ = "lectura"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"))
    fecha: Mapped[datetime] = mapped_column(TS)
    valor: Mapped[int] = mapped_column(Integer)
    medidor: Mapped[str] = mapped_column(String(12))
    origen: Mapped[str] = mapped_column(String(10))  # foto | manual
    evidencia_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("evidencia"), nullable=True)
    registrado_por: Mapped[str] = mapped_column(String(120))


class AsignacionModel(Base):
    """Chofer asignado a una unidad. Quitarlo cierra la asignación (no se borra)."""

    __tablename__ = "asignacion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"))
    nombre: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str] = mapped_column(String(20))
    desde: Mapped[date] = mapped_column(Date)
    hasta: Mapped[date | None] = mapped_column(Date, nullable=True)


class LegajoModel(Base):
    """Línea de tiempo de la unidad: append-only a nivel base (REVOKE UPDATE/DELETE)."""

    __tablename__ = "legajo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"))
    fecha: Mapped[datetime] = mapped_column(TS)
    tipo: Mapped[str] = mapped_column(String(30))
    detalle: Mapped[str] = mapped_column(Text)
    por: Mapped[str] = mapped_column(String(120))
    datos: Mapped[dict[str, Any]] = mapped_column(JSONB)


class PolizaItemModel(Base):
    """Fila del listado de la póliza flota de la aseguradora (se reemplaza al importar)."""

    __tablename__ = "poliza_item"
    __table_args__ = {"schema": ESQUEMA}

    dominio: Mapped[str] = mapped_column(String(10), primary_key=True)
    aseguradora: Mapped[str] = mapped_column(String(120))
    poliza: Mapped[str] = mapped_column(String(120))
    vigencia_hasta: Mapped[date | None] = mapped_column(Date, nullable=True)
    marca: Mapped[str] = mapped_column(String(120))
    modelo: Mapped[str] = mapped_column(String(120))
    anio: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AltaIdempotenciaModel(Base):
    """Un mismo envío del formulario de alta (misma clave) no crea dos unidades."""

    __tablename__ = "alta_idempotencia"
    __table_args__ = {"schema": ESQUEMA}

    clave: Mapped[str] = mapped_column(String(80), primary_key=True)
    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"))
    creada_en: Mapped[datetime] = mapped_column(TS)


class CorrelativoModel(Base):
    """Último número por prefijo (FL-<SEDE>-<TIPO>- y S- de los pedidos). Se bloquea al usarla."""

    __tablename__ = "correlativo"
    __table_args__ = {"schema": ESQUEMA}

    prefijo: Mapped[str] = mapped_column(String(20), primary_key=True)
    ultimo: Mapped[int] = mapped_column(Integer)


class PedidoModel(Base):
    """Pedido de mantenimiento de una unidad (en suite-tarjeta, «solicitud»)."""

    __tablename__ = "pedido"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    numero: Mapped[str] = mapped_column(String(16), unique=True)
    unidad_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("unidad"))
    descripcion: Mapped[str] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(String(12))
    prioridad: Mapped[str] = mapped_column(String(8))
    estado: Mapped[str] = mapped_column(String(12))
    reportado_por: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str] = mapped_column(String(20))
    evidencias: Mapped[list[str]] = mapped_column(JSONB)
    creado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    actualizado_por: Mapped[str] = mapped_column(String(120))
