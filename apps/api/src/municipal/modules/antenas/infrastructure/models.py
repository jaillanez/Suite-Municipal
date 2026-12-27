"""Tablas del esquema `antenas`. Las boletas son liquidaciones de Rentas: así las cobra la caja con
su número y su código de barras, una sola vez. Si algo está pago se mira siempre ahí."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, deferred, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

E = "antenas"
ESQUEMA = {"schema": E}
TS = DateTime(timezone=True)
ID = UUID(as_uuid=True)


class ConfiguracionModel(Base):
    __tablename__ = "configuracion"
    __table_args__ = ESQUEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    oficina: Mapped[str] = mapped_column(String(12))  # la que opera por el municipio
    oficinas_consulta: Mapped[list[str]] = mapped_column(ARRAY(String(12)))
    empresa: Mapped[str] = mapped_column(String(120))
    # Lo que puede hacer la empresa que inspecciona.
    empresa_carga: Mapped[bool] = mapped_column(Boolean)
    empresa_carga_existentes: Mapped[bool] = mapped_column(Boolean)
    empresa_inspecciona: Mapped[bool] = mapped_column(Boolean)
    empresa_emite: Mapped[bool] = mapped_column(Boolean)
    empresa_planes: Mapped[bool] = mapped_column(Boolean)
    empresa_deuda: Mapped[bool] = mapped_column(Boolean)
    empresa_habilita: Mapped[bool] = mapped_column(Boolean)
    empresa_anula: Mapped[bool] = mapped_column(Boolean)
    # Cobro.
    vence_mes: Mapped[int] = mapped_column(Integer)
    vence_dia: Mapped[int] = mapped_column(Integer)
    dias_boleta: Mapped[int] = mapped_column(Integer)
    dias_boleta_vencida: Mapped[int] = mapped_column(Integer)
    alta_paga_anual: Mapped[bool] = mapped_column(Boolean)
    altura_corte: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    torre_azotea: Mapped[str] = mapped_column(String(60))
    azotea_vivienda: Mapped[str] = mapped_column(String(60))
    # Planes de pago.
    cuotas_maximas: Mapped[int] = mapped_column(Integer)
    dias_primera_cuota: Mapped[int] = mapped_column(Integer)
    sistema_interes: Mapped[str] = mapped_column(String(12))
    plan_solo_vencidas: Mapped[bool] = mapped_column(Boolean)
    # Habilitación e inspección.
    exige_inspeccion: Mapped[bool] = mapped_column(Boolean)
    dias_subsanar: Mapped[int] = mapped_column(Integer)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class DocumentoModel(Base):
    """Un papel que se pide para habilitar."""

    __tablename__ = "documento"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))
    obligatorio: Mapped[bool] = mapped_column(Boolean)
    activo: Mapped[bool] = mapped_column(Boolean)
    orden: Mapped[int] = mapped_column(Integer)


class ControlModel(Base):
    """Un punto de la lista de control de la inspección."""

    __tablename__ = "control"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    texto: Mapped[str] = mapped_column(String(200))
    activo: Mapped[bool] = mapped_column(Boolean)
    orden: Mapped[int] = mapped_column(Integer)


class NumeradorModel(Base):
    __tablename__ = "numerador"
    __table_args__ = ESQUEMA

    clave: Mapped[str] = mapped_column(String(20), primary_key=True)
    ultimo: Mapped[int] = mapped_column(Integer)


class TitularModel(Base):
    """El contribuyente de las antenas. Es una lista aparte de la de Rentas: la empresa ve estos y
    ningún otro."""

    __tablename__ = "titular"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    cuit: Mapped[str] = mapped_column(String(11), unique=True)
    nombre: Mapped[str] = mapped_column(String(200))
    domicilio: Mapped[str] = mapped_column(String(300))
    correo: Mapped[str] = mapped_column(String(255))
    telefono: Mapped[str] = mapped_column(String(40))
    contacto: Mapped[str] = mapped_column(String(200))
    creado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class AntenaModel(Base):
    __tablename__ = "antena"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    numero: Mapped[int] = mapped_column(Integer, unique=True)
    titular_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.titular.id"))
    estado: Mapped[str] = mapped_column(String(12))
    tipo: Mapped[str] = mapped_column(String(12))  # vacío: todavía no se sabe
    lugar: Mapped[str] = mapped_column(String(16))
    altura: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    equipos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    domicilio: Mapped[str] = mapped_column(String(300))
    nomenclatura: Mapped[str] = mapped_column(String(15))
    latitud: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitud: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    codigo_empresa: Mapped[str] = mapped_column(String(60))  # cómo la llama la operadora
    presupuesto: Mapped[Decimal | None] = mapped_column(Importe, nullable=True)
    observaciones: Mapped[str] = mapped_column(String(1000))
    existente: Mapped[bool] = mapped_column(Boolean)  # ya estaba habilitada antes de 1908
    habilitada_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    baja_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    motivo_baja: Mapped[str] = mapped_column(String(300))
    creada_en: Mapped[datetime] = mapped_column(TS)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class InspeccionModel(Base):
    __tablename__ = "inspeccion"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    antena_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.antena.id"))
    fecha: Mapped[date] = mapped_column(Date)
    inspector: Mapped[str] = mapped_column(String(120))
    conforme: Mapped[bool] = mapped_column(Boolean)
    subsanar_hasta: Mapped[date | None] = mapped_column(Date, nullable=True)
    controles: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    observaciones: Mapped[str] = mapped_column(String(2000))
    registrada_en: Mapped[datetime] = mapped_column(TS)
    registrada_por: Mapped[str] = mapped_column(String(120))


class ArchivoModel(Base):
    """Un papel de la habilitación (con `documento_id`) o una foto o acta de una inspección."""

    __tablename__ = "archivo"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    antena_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.antena.id"))
    documento_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{E}.documento.id"), nullable=True
    )
    inspeccion_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{E}.inspeccion.id"), nullable=True
    )
    nombre: Mapped[str] = mapped_column(String(160))
    tipo: Mapped[str] = mapped_column(String(60))
    contenido: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    vigente: Mapped[bool] = mapped_column(Boolean)
    subido_en: Mapped[datetime] = mapped_column(TS)
    subido_por: Mapped[str] = mapped_column(String(120))


class PlanModel(Base):
    __tablename__ = "plan"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    titular_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.titular.id"))
    fecha: Mapped[date] = mapped_column(Date)
    modalidad: Mapped[str] = mapped_column(String(10))
    capital: Mapped[Decimal] = mapped_column(Importe)
    interes_mora: Mapped[Decimal] = mapped_column(Importe)  # antes de la quita
    quita: Mapped[Decimal] = mapped_column(Importe)
    tasa: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    sistema_interes: Mapped[str] = mapped_column(String(12))
    baja_el: Mapped[date | None] = mapped_column(Date, nullable=True)
    motivo_baja: Mapped[str] = mapped_column(String(300))
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))


class CuotaModel(Base):
    __tablename__ = "cuota"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.plan.id"))
    numero: Mapped[int] = mapped_column(Integer)
    vence_el: Mapped[date] = mapped_column(Date)
    capital: Mapped[Decimal] = mapped_column(Importe)
    interes: Mapped[Decimal] = mapped_column(Importe)


class CargoModel(Base):
    """Algo que la antena tiene que pagar."""

    __tablename__ = "cargo"
    __table_args__ = ESQUEMA

    id: Mapped[uuid.UUID] = mapped_column(ID, primary_key=True)
    antena_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.antena.id"))
    titular_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.titular.id"))
    tipo: Mapped[str] = mapped_column(String(12))
    anio: Mapped[int] = mapped_column(Integer)
    concepto_codigo: Mapped[str] = mapped_column(ForeignKey("rentas.concepto.codigo"))
    detalle: Mapped[str] = mapped_column(String(250))
    importe: Mapped[Decimal] = mapped_column(Importe)
    vence_el: Mapped[date | None] = mapped_column(Date, nullable=True)  # sin fecha: no lleva mora
    pasos: Mapped[list[dict[str, str | None]]] = mapped_column(JSONB)
    normas: Mapped[str] = mapped_column(String(300))
    plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(f"{E}.plan.id"), nullable=True)
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(String(300))
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))


class BoletaModel(Base):
    """De quién es la liquidación y, si es de un plan, qué cuota paga."""

    __tablename__ = "boleta"
    __table_args__ = ESQUEMA

    liquidacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rentas.liquidacion.id"), primary_key=True
    )
    titular_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.titular.id"))
    cuota_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(f"{E}.cuota.id"), nullable=True)


class BoletaCargoModel(Base):
    __tablename__ = "boleta_cargo"
    __table_args__ = ESQUEMA

    liquidacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{E}.boleta.liquidacion_id"), primary_key=True
    )
    cargo_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{E}.cargo.id"), primary_key=True)
