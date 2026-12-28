"""Tablas del esquema `rentas`."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, deferred, mapped_column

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
    aplica_tope: Mapped[bool]
    dias_vencimiento: Mapped[int] = mapped_column(Integer)  # días para pagar una liquidación
    # Qué puede hacer la oficina de Comercio con el registro que comparte con Rentas.
    comercio_carga: Mapped[bool] = mapped_column(Boolean)
    comercio_ve_deuda: Mapped[bool] = mapped_column(Boolean)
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


# --- Informes del sistema actual de Rentas (solo consulta) -------------------------------------


class InformeModel(Base):
    """Un Excel subido. Al borrarlo se va todo lo que trajo."""

    __tablename__ = "informe"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(10))
    fecha: Mapped[date] = mapped_column(Date)  # a qué día son los datos
    detalle: Mapped[str] = mapped_column(String(200))
    huella: Mapped[str] = mapped_column(String(64))  # para no subir dos veces el mismo archivo
    cantidad: Mapped[int] = mapped_column(Integer)
    sin_leer: Mapped[int] = mapped_column(Integer)
    subido_por: Mapped[str] = mapped_column(String(120))
    subido_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InformeInmuebleModel(Base):
    __tablename__ = "informe_inmueble"
    __table_args__ = ESQUEMA

    informe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rentas.informe.id"), primary_key=True)
    nomenclatura: Mapped[str] = mapped_column(String(15), primary_key=True)
    titular: Mapped[str] = mapped_column(String(200))
    domicilio: Mapped[str] = mapped_column(String(300))
    barrio: Mapped[str] = mapped_column(String(100))
    parcela: Mapped[str] = mapped_column(String(40))
    alta: Mapped[date | None] = mapped_column(Date)
    baja: Mapped[date | None] = mapped_column(Date)


class InformeCuotaModel(Base):
    """Una cuota de la cuenta corriente. El inmueble es el único de su informe."""

    __tablename__ = "informe_cuota"
    __table_args__ = ESQUEMA

    informe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rentas.informe.id"), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, primary_key=True)
    cuota: Mapped[int] = mapped_column(Integer, primary_key=True)
    importe: Mapped[Decimal] = mapped_column(Importe)
    bonificacion: Mapped[Decimal] = mapped_column(Importe)
    vence_el: Mapped[date | None] = mapped_column(Date)
    pagada_el: Mapped[date | None] = mapped_column(Date)
    plan: Mapped[str] = mapped_column(String(20))


class InformePlanModel(Base):
    __tablename__ = "informe_plan"
    __table_args__ = ESQUEMA

    informe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rentas.informe.id"), primary_key=True)
    numero: Mapped[int] = mapped_column(Integer, primary_key=True)
    nomenclatura: Mapped[str] = mapped_column(String(15))
    titular: Mapped[str] = mapped_column(String(200))
    domicilio: Mapped[str] = mapped_column(String(300))
    emitido_el: Mapped[date | None] = mapped_column(Date)
    cuotas: Mapped[int] = mapped_column(Integer)
    impagas: Mapped[int] = mapped_column(Integer)
    suscriptor: Mapped[str] = mapped_column(String(200))
    documento: Mapped[str] = mapped_column(String(11))
    telefono: Mapped[str] = mapped_column(String(60))
    correo: Mapped[str] = mapped_column(String(120))


# --- Ficha de cada persona o empresa -----------------------------------------------------------


class ContribuyenteModel(Base):
    """Una persona (DNI de 8 números) o empresa (CUIT). El resto sale de cada módulo."""

    __tablename__ = "contribuyente"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    documento: Mapped[str] = mapped_column(String(11), unique=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Lo que carga Rentas. Sin nombre: solo se conoce el documento.
    cuit: Mapped[str] = mapped_column(String(11), default="")
    nombre: Mapped[str] = mapped_column(String(200), default="")
    apellido: Mapped[str] = mapped_column(String(100), default="")
    nombres: Mapped[str] = mapped_column(String(100), default="")
    razon_social: Mapped[str] = mapped_column(String(200), default="")
    naturaleza: Mapped[str] = mapped_column(String(20), default="")
    condicion_iva: Mapped[str] = mapped_column(String(25), default="")
    categoria_monotributo: Mapped[str] = mapped_column(String(1), default="")
    ingresos_brutos: Mapped[str] = mapped_column(String(30), default="")
    riva: Mapped[bool] = mapped_column(Boolean, default=False)
    domicilio: Mapped[str] = mapped_column(String(700), default="")  # el real, en un renglón
    real: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    fiscal: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    avisos: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    celular: Mapped[str] = mapped_column(String(40), default="")
    telefono: Mapped[str] = mapped_column(String(40), default="")
    correo: Mapped[str] = mapped_column(String(255), default="")
    representante: Mapped[str] = mapped_column(String(200), default="")
    representante_documento: Mapped[str] = mapped_column(String(11), default="")
    representante_cargo: Mapped[str] = mapped_column(String(80), default="")
    representante_celular: Mapped[str] = mapped_column(String(40), default="")
    representante_correo: Mapped[str] = mapped_column(String(255), default="")
    observaciones: Mapped[str] = mapped_column(String(1000), default="")
    baja_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    motivo_baja: Mapped[str] = mapped_column(String(300), default="")
    version: Mapped[int] = mapped_column(Integer, default=0)
    actualizado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actualizado_por: Mapped[str] = mapped_column(String(120), default="")


class ContribuyenteInmuebleModel(Base):
    """Un inmueble suyo, confirmado por alguien de Rentas."""

    __tablename__ = "contribuyente_inmueble"
    __table_args__ = ESQUEMA

    contribuyente_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rentas.contribuyente.id"), primary_key=True
    )
    nomenclatura: Mapped[str] = mapped_column(String(15), primary_key=True)
    confirmado_por: Mapped[str] = mapped_column(String(120))
    confirmado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# --- Registro: lo que carga Rentas -------------------------------------------------------------


class InmuebleModel(Base):
    """Un inmueble cargado o corregido en 1908. Los informes subidos no lo tocan."""

    __tablename__ = "inmueble"
    __table_args__ = ESQUEMA

    nomenclatura: Mapped[str] = mapped_column(String(15), primary_key=True)
    domicilio: Mapped[str] = mapped_column(String(700))  # ``partes`` en un renglón
    partes: Mapped[dict[str, str]] = mapped_column(JSONB)
    distrito: Mapped[str] = mapped_column(String(20))
    tipo: Mapped[str] = mapped_column(String(10))
    categoria: Mapped[str] = mapped_column(String(1))  # vacía: falta definirla
    propiedad_horizontal: Mapped[bool] = mapped_column(Boolean)
    unidades_excedentes: Mapped[int] = mapped_column(Integer)
    subdivision: Mapped[str] = mapped_column(String(10))
    unidades_resultantes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    consorcio: Mapped[str] = mapped_column(String(200))
    cloaca: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    superficie: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    superficie_cubierta: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    vivienda_unica: Mapped[bool] = mapped_column(Boolean)
    latitud: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitud: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    observaciones: Mapped[str] = mapped_column(String(1000))
    baja_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    motivo_baja: Mapped[str] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ComercioModel(Base):
    """La inscripción en el Registro Comercial. La habilitación está en Habilitaciones."""

    __tablename__ = "comercio"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    contribuyente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rentas.contribuyente.id"))
    numero: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    solicitud_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), unique=True, nullable=True
    )
    nombre: Mapped[str] = mapped_column(String(200))
    rubro: Mapped[str] = mapped_column(String(120))
    domicilio: Mapped[str] = mapped_column(String(700))  # ``partes`` en un renglón
    partes: Mapped[dict[str, str]] = mapped_column(JSONB)
    nomenclatura: Mapped[str] = mapped_column(String(15))
    modalidad: Mapped[str] = mapped_column(String(20))
    regimen: Mapped[str] = mapped_column(String(20))
    zona: Mapped[str] = mapped_column(String(1))
    inicio_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    inscripto_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    superficie: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    tenencia: Mapped[str] = mapped_column(String(10))
    galeria: Mapped[str] = mapped_column(String(200))
    ingresos: Mapped[Decimal | None] = mapped_column(Importe, nullable=True)
    ingresos_mes: Mapped[date | None] = mapped_column(Date, nullable=True)
    declarado_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    estacional: Mapped[bool] = mapped_column(Boolean)
    alumnos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    libreta_vence_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    manipulacion_vence_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    concesion_hasta: Mapped[date | None] = mapped_column(Date, nullable=True)
    mesas_m2: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    boxes: Mapped[int] = mapped_column(Integer)
    anuncios: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    celular: Mapped[str] = mapped_column(String(40))
    correo: Mapped[str] = mapped_column(String(255))
    latitud: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitud: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    observaciones: Mapped[str] = mapped_column(String(1000))
    baja_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    motivo_baja: Mapped[str] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actualizado_por: Mapped[str] = mapped_column(String(120))


class DocumentoModel(Base):
    """Un archivo de un contribuyente, un inmueble o un comercio (de uno solo)."""

    __tablename__ = "documento"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    contribuyente_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rentas.contribuyente.id"), nullable=True
    )
    nomenclatura: Mapped[str | None] = mapped_column(String(15), nullable=True)
    comercio_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rentas.comercio.id"), nullable=True
    )
    descripcion: Mapped[str] = mapped_column(String(120))
    nombre_archivo: Mapped[str] = mapped_column(String(160))
    tipo: Mapped[str] = mapped_column(String(100))
    tamano: Mapped[int] = mapped_column(Integer)
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    subido_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    subido_por: Mapped[str] = mapped_column(String(120))
    quitado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quitado_por: Mapped[str] = mapped_column(String(120), default="")


class CambioModel(Base):
    """Solo se agrega: quién cambió qué. ``campos`` es {campo: [antes, después]}."""

    __tablename__ = "cambio"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    contribuyente_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rentas.contribuyente.id"), nullable=True
    )
    nomenclatura: Mapped[str | None] = mapped_column(String(15), nullable=True)
    comercio_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rentas.comercio.id"), nullable=True
    )
    en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    por: Mapped[str] = mapped_column(String(120))
    que: Mapped[str] = mapped_column(String(200))
    campos: Mapped[dict[str, list[str]]] = mapped_column(JSONB)
