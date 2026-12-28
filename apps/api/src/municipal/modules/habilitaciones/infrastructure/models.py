"""Tablas del esquema `habilitaciones` (Comercio, traído de suite-tarjeta).

Los historiales, las inspecciones, los decretos, las visitas y las notas del padrón son
append-only a nivel base (la app no los modifica ni los borra). Los archivos se guardan en la
base, como los de proveedores: no se sirven por ninguna ruta pública.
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
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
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
    # Dónde se presenta un descargo: va en el acta. Sin oficina y contacto no se puede firmar.
    descargo_oficina: Mapped[str] = mapped_column(String(200))
    descargo_horario: Mapped[str] = mapped_column(String(200))
    descargo_contacto: Mapped[str] = mapped_column(String(200))
    inspector_sin_senal_horas: Mapped[int] = mapped_column(Integer)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class CalleModel(Base):
    """Calles para elegir en el formulario (la calle no se escribe libre)."""

    __tablename__ = "calle"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))  # único junto con el cardinal
    activa: Mapped[bool] = mapped_column(Boolean)
    nombre_normalizado: Mapped[str] = mapped_column(String(200))
    tipo_via: Mapped[str] = mapped_column(String(20))
    cardinal: Mapped[str] = mapped_column(String(10))  # SIN | NORTE | SUR | ESTE | OESTE
    numero_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    numero_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rango_aproximado: Mapped[bool] = mapped_column(Boolean)  # avisa, no rechaza
    lat: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    lon: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    origen: Mapped[str] = mapped_column(String(20))


class VarianteCalleModel(Base):
    """Cómo escribe la gente una calle. Sin confirmar, es una propuesta que una persona revisa."""

    __tablename__ = "calle_variante"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    calle_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("calle"))
    normalizada: Mapped[str] = mapped_column(String(200), unique=True)
    original: Mapped[str] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(String(20))  # REGLA | SIMILITUD | MODELO | MANUAL
    confirmada_por: Mapped[str | None] = mapped_column(String(120), nullable=True)
    confirmada_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    justificacion: Mapped[str] = mapped_column(Text)
    impacto: Mapped[int] = mapped_column(Integer)  # cuántas direcciones resuelve
    creada_en: Mapped[datetime] = mapped_column(TS)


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
    # Huella del código SOL-XXXX-XXXX que anotó la persona: no cambia al renovar el enlace.
    codigo_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    codigo_vence_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    presentada_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    padron_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("padron"), nullable=True)
    # Repetida de otra solicitud: no está en la bandeja y sus papeles se ven desde esa.
    unificada_en_id: Mapped[uuid.UUID | None] = mapped_column(
        ID, _fk("solicitud"), nullable=True, index=True
    )
    # El correo figura con más de un DNI y la oficina revisó que esta es de quien lo tiene.
    correo_revisado: Mapped[bool] = mapped_column(Boolean, default=False)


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
    # Comercio la mandó a inspeccionar: se ofrece al armar una ruta hasta que haya resultado.
    inspeccion_pedida_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    padron_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("padron"), nullable=True)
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


# --- Padrón comercial --------------------------------------------------------------------------


class PadronModel(Base):
    """Comercio del padrón municipal. La inscripción es la clave y no se edita."""

    __tablename__ = "padron"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    inscripcion: Mapped[str] = mapped_column(String(80), unique=True)
    cuit: Mapped[str] = mapped_column(String(13))
    razon_social: Mapped[str] = mapped_column(String(200))
    nombre_titular: Mapped[str] = mapped_column(String(200))
    nombre_fantasia: Mapped[str] = mapped_column(String(200))
    rubro: Mapped[str] = mapped_column(String(120))
    localidad: Mapped[str] = mapped_column(String(80))
    domicilio_declarado: Mapped[str] = mapped_column(Text)  # el del padrón
    domicilio_encontrado: Mapped[str] = mapped_column(Text)  # el que se averiguó
    revisar_domicilio: Mapped[bool] = mapped_column(Boolean)  # los dos no coinciden
    nomenclatura: Mapped[str] = mapped_column(String(12))
    nomenclatura_registrada_en: Mapped[date | None] = mapped_column(Date, nullable=True)
    telefono: Mapped[str] = mapped_column(String(40))
    lat: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    lon: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    instagram: Mapped[str] = mapped_column(Text)
    facebook: Mapped[str] = mapped_column(Text)
    web: Mapped[str] = mapped_column(Text)
    whatsapp: Mapped[str] = mapped_column(String(40))
    investigado: Mapped[bool] = mapped_column(Boolean)
    posible_nuevo: Mapped[bool] = mapped_column(Boolean)  # visto en la calle, sin inscripción
    origen: Mapped[str] = mapped_column(String(20))
    procedencia: Mapped[dict[str, Any]] = mapped_column(JSONB)  # campo → de dónde salió
    busqueda: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    creado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime] = mapped_column(TS)

    @property
    def inscripcion_visible(self) -> str:
        """Un posible comercio no está inscripto: su clave interna no se muestra."""
        return "" if self.posible_nuevo else self.inscripcion


class NotaPadronModel(Base):
    __tablename__ = "padron_nota"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    padron_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("padron"))
    texto: Mapped[str] = mapped_column(Text)
    por: Mapped[str] = mapped_column(String(120))
    fecha: Mapped[datetime] = mapped_column(TS)


class CambioPadronModel(Base):
    __tablename__ = "padron_cambio"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    padron_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("padron"))
    accion: Mapped[str] = mapped_column(String(40))
    detalle: Mapped[str] = mapped_column(Text)
    por: Mapped[str] = mapped_column(String(120))
    fecha: Mapped[datetime] = mapped_column(TS)


class FotoPadronModel(Base):
    """Al quitarla deja de verse, pero no se borra."""

    __tablename__ = "padron_foto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    padron_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("padron"))
    tipo: Mapped[str] = mapped_column(String(60))
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    quitada_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    quitada_por: Mapped[str] = mapped_column(String(120))
    por: Mapped[str] = mapped_column(String(120))
    fecha: Mapped[datetime] = mapped_column(TS)


# --- Inspectores, rutas y visitas --------------------------------------------------------------


class ItemControlModel(Base):
    """Lo que el inspector controla en el local. Se da de baja, no se borra."""

    __tablename__ = "item_control"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    texto: Mapped[str] = mapped_column(String(200))
    orden: Mapped[int] = mapped_column(Integer)
    activo: Mapped[bool] = mapped_column(Boolean)
    creado_en: Mapped[datetime] = mapped_column(TS)


class InspectorModel(Base):
    """Quien sale a inspeccionar. No necesita integrar la oficina: ve solo sus rutas."""

    __tablename__ = "inspector"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))  # con el que ingresa; vacío: sin usuario
    activo: Mapped[bool] = mapped_column(Boolean)
    credencial_codigo: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    credencial_vence_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    foto_tipo: Mapped[str] = mapped_column(String(60))
    foto: Mapped[bytes | None] = deferred(mapped_column(LargeBinary, nullable=True))
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class RutaModel(Base):
    __tablename__ = "ruta"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160))
    fecha: Mapped[date] = mapped_column(Date)
    inspector_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("inspector"), nullable=True)
    estado: Mapped[str] = mapped_column(String(20))
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)
    cerrada_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    resumen: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class RelevamientoModel(Base):
    """La visita. Append-only: si hubo un error, se registra otra."""

    __tablename__ = "relevamiento"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    clave: Mapped[str] = mapped_column(String(80), unique=True)  # la genera el dispositivo
    padron_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("padron"), nullable=True)
    inscripcion: Mapped[str] = mapped_column(String(80))
    inspector_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("inspector"))
    fecha_visita: Mapped[datetime] = mapped_column(TS)
    lat: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    lon: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    datos: Mapped[dict[str, Any]] = mapped_column(JSONB)
    firma_estado: Mapped[str] = mapped_column(String(20))
    firma_texto: Mapped[str] = mapped_column(Text)  # exacto, como se mostró
    firma_version: Mapped[str] = mapped_column(String(40))
    firmante_nombre: Mapped[str] = mapped_column(String(200))
    firmante_dni: Mapped[str] = mapped_column(String(20))
    firma_motivo: Mapped[str] = mapped_column(Text)
    firmado_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    recibido_en: Mapped[datetime] = mapped_column(TS)


class FotoRelevamientoModel(Base):
    __tablename__ = "relevamiento_foto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    relevamiento_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("relevamiento"))
    tipo_foto: Mapped[str] = mapped_column(String(20))  # fachada | boleta | firma
    tipo: Mapped[str] = mapped_column(String(60))
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    recibida_en: Mapped[datetime] = mapped_column(TS)


class DerivacionModel(Base):
    """Pedido de inspección de Atención al Vecino (Riva+). El reclamo y su estado son de allá;
    acá solo está lo necesario para ir a mirar y si ya se fue."""

    __tablename__ = "derivacion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    externo_id: Mapped[str] = mapped_column(String(80), unique=True)
    codigo: Mapped[str] = mapped_column(String(40))
    detalle: Mapped[str] = mapped_column(Text)
    referencia: Mapped[str] = mapped_column(String(200))
    domicilio: Mapped[str] = mapped_column(String(300))
    lat: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    lon: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    estado: Mapped[str] = mapped_column(String(20))  # PENDIENTE | EN_RUTA | INSPECCIONADA | ANULADA
    recibida_en: Mapped[datetime] = mapped_column(TS)
    inspeccionada_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)


class ParadaModel(Base):
    __tablename__ = "parada"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    ruta_id: Mapped[uuid.UUID] = mapped_column(ID, _fk("ruta"))
    orden: Mapped[int] = mapped_column(Integer)
    padron_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("padron"), nullable=True)
    habilitacion_id: Mapped[uuid.UUID | None] = mapped_column(
        ID, _fk("habilitacion"), nullable=True
    )
    derivacion_id: Mapped[uuid.UUID | None] = mapped_column(ID, _fk("derivacion"), nullable=True)
    inscripcion: Mapped[str] = mapped_column(String(80))
    nombre: Mapped[str] = mapped_column(String(200))
    domicilio: Mapped[str] = mapped_column(String(300))
    calle: Mapped[str] = mapped_column(String(200))  # normalizada; vacía si no se reconoció
    numero: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cardinal: Mapped[str] = mapped_column(String(10))
    lat: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    lon: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    precision: Mapped[str] = mapped_column(String(20))
    motivo: Mapped[str] = mapped_column(Text)
    resultado: Mapped[str | None] = mapped_column(String(20), nullable=True)
    conforme: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    observaciones: Mapped[str] = mapped_column(Text)
    relevamiento_id: Mapped[uuid.UUID | None] = mapped_column(
        ID, _fk("relevamiento"), nullable=True
    )
    marcada_en: Mapped[datetime | None] = mapped_column(TS, nullable=True)
