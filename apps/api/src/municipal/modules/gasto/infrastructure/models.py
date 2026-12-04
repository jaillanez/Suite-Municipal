from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = "gasto"
TS = DateTime(timezone=True)


class ConfiguracionModel(Base):
    """Qué oficina hace cada paso (una sola fila, id = 1)."""

    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    oficina_contaduria: Mapped[str] = mapped_column(String(12))
    oficina_hacienda: Mapped[str] = mapped_column(String(12))
    oficina_auditoria: Mapped[str] = mapped_column(String(12))
    oficina_legal: Mapped[str] = mapped_column(String(12))
    oficina_intendencia: Mapped[str] = mapped_column(String(12))
    oficina_suministro: Mapped[str] = mapped_column(String(12))  # recepción de bienes
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class FormaContratacionModel(Base):
    __tablename__ = "forma_contratacion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True)
    activa: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class NumeradorModel(Base):
    """Último número usado por año: `preventiva` (Contaduría) e `intervencion` (Auditoría)."""

    __tablename__ = "numerador"
    __table_args__ = {"schema": ESQUEMA}

    tipo: Mapped[str] = mapped_column(String(20), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ultimo: Mapped[int] = mapped_column(Integer)


class AfectadoPrevioModel(Base):
    """Lo que Contaduría ya había afectado en la partida antes de usar el sistema."""

    __tablename__ = "afectado_previo"
    __table_args__ = {"schema": ESQUEMA}

    partida_codigo: Mapped[str] = mapped_column(
        String(11), ForeignKey("contabilidad.partida.codigo"), primary_key=True
    )
    anio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    importe: Mapped[Decimal] = mapped_column(Importe)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class PreventivaModel(Base):
    __tablename__ = "preventiva"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    expediente_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("expedientes.expediente.id")
    )
    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("compras.pedido.id")
    )
    forma_contratacion: Mapped[str] = mapped_column(String(120))
    importe: Mapped[Decimal] = mapped_column(Importe)
    anulada: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulada_por: Mapped[str | None] = mapped_column(String(120))
    anulada_en: Mapped[datetime | None] = mapped_column(TS)
    factibilidad_por: Mapped[str | None] = mapped_column(String(120))
    factibilidad_en: Mapped[datetime | None] = mapped_column(TS)
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)


class LineaPreventivaModel(Base):
    __tablename__ = "preventiva_linea"
    __table_args__ = {"schema": ESQUEMA}

    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.preventiva.id"), primary_key=True
    )
    partida_codigo: Mapped[str] = mapped_column(
        String(11), ForeignKey("contabilidad.partida.codigo"), primary_key=True
    )
    saldo_previo: Mapped[Decimal] = mapped_column(Importe)  # saldo al emitirla, como en el papel
    importe: Mapped[Decimal] = mapped_column(Importe)


class IntervencionModel(Base):
    __tablename__ = "intervencion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    caracter: Mapped[str] = mapped_column(String(20))  # preventiva o concomitante
    fecha: Mapped[date] = mapped_column(Date)
    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.preventiva.id")
    )
    # Solo la concomitante: la orden de pago intervenida (tesoreria.orden_pago; la clave foránea
    # está en la base, acá no se declara para no atar este módulo al de tesorería).
    orden_pago_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resultado: Mapped[str] = mapped_column(String(30))
    observaciones: Mapped[str] = mapped_column(Text)
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)


class DictamenModel(Base):
    __tablename__ = "dictamen"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    fecha: Mapped[date] = mapped_column(Date)
    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.preventiva.id")
    )
    conforme: Mapped[bool] = mapped_column(Boolean)
    texto: Mapped[str] = mapped_column(Text)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class DecretoModel(Base):
    __tablename__ = "decreto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.preventiva.id")
    )
    texto: Mapped[str] = mapped_column(Text)  # lo que autoriza, por proveedor y monto
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


# --- Etapa 9: recepción, facturas y compromiso --------------------------------------------------


class RemitoModel(Base):
    """Remito conformado por Suministro, uno vigente por proveedor adjudicado."""

    __tablename__ = "remito"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.preventiva.id")
    )
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    proveedor_nombre: Mapped[str] = mapped_column(String(200))
    numero: Mapped[str] = mapped_column(String(30))
    fecha: Mapped[date] = mapped_column(Date)
    observaciones: Mapped[str] = mapped_column(Text)
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class FacturaModel(Base):
    """Factura del proveedor, agregada por Compras. Una vigente por proveedor adjudicado."""

    __tablename__ = "factura"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.preventiva.id")
    )
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    proveedor_nombre: Mapped[str] = mapped_column(String(200))
    tipo: Mapped[str] = mapped_column(String(1))
    punto_venta: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    importe: Mapped[Decimal] = mapped_column(Importe)
    cae: Mapped[str] = mapped_column(String(14))
    anulada: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulada_por: Mapped[str | None] = mapped_column(String(120))
    anulada_en: Mapped[datetime | None] = mapped_column(TS)
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)


class CompromisoModel(Base):
    """Afectación presupuestaria: compromiso de gastos (Contaduría). Uno por preventiva."""

    __tablename__ = "compromiso"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.preventiva.id")
    )
    importe: Mapped[Decimal] = mapped_column(Importe)
    texto: Mapped[str] = mapped_column(Text)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class LineaCompromisoModel(Base):
    """Lo que el compromiso imputa definitivamente, por factura (proveedor)."""

    __tablename__ = "compromiso_linea"
    __table_args__ = {"schema": ESQUEMA}

    compromiso_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.compromiso.id"), primary_key=True
    )
    factura_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.factura.id"), primary_key=True
    )
    proveedor_nombre: Mapped[str] = mapped_column(String(200))
    importe: Mapped[Decimal] = mapped_column(Importe)
