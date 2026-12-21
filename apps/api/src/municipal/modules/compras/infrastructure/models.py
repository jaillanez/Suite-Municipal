from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = "compras"
TS = DateTime(timezone=True)
# Cantidad pedida (hasta 3 decimales) y precio unitario de un presupuesto (4 decimales, como el
# cuadro comparativo real). Los importes (cantidad × precio) se calculan en pesos con 2 decimales.
Cantidad = Numeric(14, 3, asdecimal=True)
PrecioUnitario = Numeric(18, 4, asdecimal=True)


class ConfiguracionModel(Base):
    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)  # siempre 1
    oficina_compras: Mapped[str] = mapped_column(String(12))
    max_presupuestos: Mapped[int] = mapped_column(Integer)
    datos_obligatorios: Mapped[list[str]] = mapped_column(JSONB)  # para confirmar un pedido
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ArticuloModel(Base):
    __tablename__ = "articulo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    codigo: Mapped[str] = mapped_column(String(20), unique=True)
    descripcion: Mapped[str] = mapped_column(String(200))
    unidad: Mapped[str] = mapped_column(String(40))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class NumeradorModel(Base):
    __tablename__ = "numerador"
    __table_args__ = {"schema": ESQUEMA}

    anio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ultimo: Mapped[int] = mapped_column(Integer)


class PedidoModel(Base):
    __tablename__ = "pedido"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    expediente_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("expedientes.expediente.id"), unique=True
    )
    oficina_solicitante: Mapped[str] = mapped_column(String(12))
    oficina_destino: Mapped[str] = mapped_column(String(12))
    fecha: Mapped[date] = mapped_column(Date)
    observaciones: Mapped[str] = mapped_column(Text)
    justificacion: Mapped[str] = mapped_column(Text, default="")
    lugar_entrega: Mapped[str] = mapped_column(String(200), default="")
    valor_estimado: Mapped[Decimal | None] = mapped_column(Importe)
    fecha_necesaria: Mapped[date | None] = mapped_column(Date)
    rubro_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.rubro.id")
    )
    # Partida que sugiere la oficina: orienta, no reserva. La imputación la hace Contaduría.
    partida_codigo: Mapped[str | None] = mapped_column(
        String(11), ForeignKey("contabilidad.partida.codigo")
    )
    necesidad_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("presupuesto.necesidad.id")
    )
    estado: Mapped[str] = mapped_column(String(12))
    creado_en: Mapped[datetime] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    confirmado_en: Mapped[datetime | None] = mapped_column(TS)
    confirmado_por: Mapped[str | None] = mapped_column(String(120))
    adjudicado_en: Mapped[datetime | None] = mapped_column(TS)
    adjudicado_por: Mapped[str | None] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class ItemModel(Base):
    __tablename__ = "pedido_item"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pedido.id")
    )
    orden: Mapped[int] = mapped_column(Integer)
    descripcion: Mapped[str] = mapped_column(String(300))
    cantidad: Mapped[Decimal] = mapped_column(Cantidad)
    unidad: Mapped[str] = mapped_column(String(40))
    articulo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.articulo.id")
    )
    presupuesto_adjudicado_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.presupuesto.id")
    )
    motivo_adjudicacion: Mapped[str] = mapped_column(Text)


class PresupuestoModel(Base):
    __tablename__ = "presupuesto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pedido.id")
    )
    columna: Mapped[int] = mapped_column(Integer)
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    # Copia de los datos del proveedor al momento de cotizar (el cuadro no cambia si después
    # el proveedor corrige su razón social).
    proveedor_cuit: Mapped[str] = mapped_column(String(11))
    proveedor_nombre: Mapped[str] = mapped_column(String(200))
    fecha: Mapped[date] = mapped_column(Date)
    cargado_en: Mapped[datetime] = mapped_column(TS)
    cargado_por: Mapped[str] = mapped_column(String(120))


class PrecioModel(Base):
    __tablename__ = "precio"
    __table_args__ = {"schema": ESQUEMA}

    presupuesto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.presupuesto.id"), primary_key=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pedido_item.id"), primary_key=True
    )
    precio_unitario: Mapped[Decimal] = mapped_column(PrecioUnitario)
