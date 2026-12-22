from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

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
Porcentaje = Numeric(5, 2, asdecimal=True)


class ConfiguracionModel(Base):
    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)  # siempre 1
    oficina_compras: Mapped[str] = mapped_column(String(12))
    max_presupuestos: Mapped[int] = mapped_column(Integer)
    datos_obligatorios: Mapped[list[str]] = mapped_column(JSONB)  # para confirmar un pedido
    invitar_por_correo: Mapped[bool] = mapped_column(Boolean, default=False)
    # Avisar si la misma oficina pidió lo mismo dentro de estos días; vacío = no se avisa.
    dias_repetidos: Mapped[int | None] = mapped_column(Integer)
    # Avisar si un precio supera en más de este porcentaje al último pagado; vacío = no se avisa.
    aviso_suba_pct: Mapped[int | None] = mapped_column(Integer)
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
    # Nadie lo cotizó y Compras lo dejó afuera de la adjudicación.
    desierto: Mapped[bool] = mapped_column(Boolean, default=False)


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
    valido_hasta: Mapped[date | None] = mapped_column(Date)
    plazo_entrega: Mapped[str] = mapped_column(String(200), default="")
    forma_pago: Mapped[str] = mapped_column(String(200), default="")
    origen: Mapped[str] = mapped_column(String(10), default="compras")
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


class ArchivoPresupuestoModel(Base):
    """El presupuesto original, como lo mandó el proveedor (uno por presupuesto)."""

    __tablename__ = "presupuesto_archivo"
    __table_args__ = {"schema": ESQUEMA}

    presupuesto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.presupuesto.id"), primary_key=True
    )
    nombre: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(40))
    tamano: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    contenido: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    subido_en: Mapped[datetime] = mapped_column(TS)


class SolicitudModel(Base):
    """El pedido de precios de un pedido de compra: hasta cuándo se recibe y condiciones."""

    __tablename__ = "solicitud"
    __table_args__ = {"schema": ESQUEMA}

    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pedido.id"), primary_key=True
    )
    cierre_en: Mapped[datetime] = mapped_column(TS)
    condiciones: Mapped[str] = mapped_column(Text)
    creada_en: Mapped[datetime] = mapped_column(TS)
    creada_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class InvitacionModel(Base):
    __tablename__ = "invitacion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.solicitud.pedido_id")
    )
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    proveedor_nombre: Mapped[str] = mapped_column(String(200))
    creada_en: Mapped[datetime] = mapped_column(TS)
    creada_por: Mapped[str] = mapped_column(String(120))
    # Enlace personal: se guarda solo el hash SHA-256 del token, nunca el token.
    enlace_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    enlace_en: Mapped[datetime | None] = mapped_column(TS)
    enviada_en: Mapped[datetime | None] = mapped_column(TS)  # por correo
    respondida_en: Mapped[datetime | None] = mapped_column(TS)  # mandó precios con el enlace
    no_cotiza_en: Mapped[datetime | None] = mapped_column(TS)
    no_cotiza_motivo: Mapped[str] = mapped_column(String(500), default="")


class TipoReglaModel(Base):
    """Lo que exige un tipo de contratación desde una fecha. El tipo es la «forma de contratación»
    que figura en la imputación preventiva: hay una sola lista."""

    __tablename__ = "tipo_regla"
    __table_args__ = {"schema": ESQUEMA}

    forma_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gasto.forma_contratacion.id"), primary_key=True
    )
    vigente_desde: Mapped[date] = mapped_column(Date, primary_key=True)
    tope: Mapped[Decimal | None] = mapped_column(Importe)
    sin_tope: Mapped[bool] = mapped_column(Boolean)
    minimo_presupuestos: Mapped[int | None] = mapped_column(Integer)
    lleva_pliego: Mapped[bool] = mapped_column(Boolean)
    garantia_oferta: Mapped[bool] = mapped_column(Boolean)
    garantia_oferta_pct: Mapped[Decimal | None] = mapped_column(Porcentaje)
    garantia_cumplimiento: Mapped[bool] = mapped_column(Boolean)
    garantia_cumplimiento_pct: Mapped[Decimal | None] = mapped_column(Porcentaje)
    norma: Mapped[str] = mapped_column(String(120))
    impide_adjudicar: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ContratacionModel(Base):
    """El tipo de contratación que eligió Compras para un pedido, y por qué."""

    __tablename__ = "contratacion"
    __table_args__ = {"schema": ESQUEMA}

    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pedido.id"), primary_key=True
    )
    forma_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gasto.forma_contratacion.id")
    )
    sugerida_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gasto.forma_contratacion.id")
    )
    importe: Mapped[Decimal | None] = mapped_column(Importe)  # con el que se sugirió
    fecha: Mapped[date] = mapped_column(Date)  # rigen los valores vigentes ese día
    motivo: Mapped[str] = mapped_column(Text)  # si no es el sugerido
    motivo_adjudicacion: Mapped[str] = mapped_column(Text)  # si se adjudicó sin cumplir algo
    elegida_en: Mapped[datetime] = mapped_column(TS)
    elegida_por: Mapped[str] = mapped_column(String(120))


class PliegoModel(Base):
    __tablename__ = "pliego"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pedido.id")
    )
    descripcion: Mapped[str] = mapped_column(String(120))
    nombre: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(40))
    tamano: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    contenido: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    subido_en: Mapped[datetime] = mapped_column(TS)
    subido_por: Mapped[str] = mapped_column(String(120))


class GarantiaModel(Base):
    """Garantía que dejó un proveedor. Compras la registra y anota cuándo la devuelve."""

    __tablename__ = "garantia"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pedido_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pedido.id")
    )
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    proveedor_nombre: Mapped[str] = mapped_column(String(200))
    clase: Mapped[str] = mapped_column(String(12))
    instrumento: Mapped[str] = mapped_column(String(200))
    importe: Mapped[Decimal] = mapped_column(Importe)
    recibida_el: Mapped[date] = mapped_column(Date)
    vence_el: Mapped[date | None] = mapped_column(Date)
    devuelta_el: Mapped[date | None] = mapped_column(Date)
    creada_en: Mapped[datetime] = mapped_column(TS)
    creada_por: Mapped[str] = mapped_column(String(120))
    devuelta_por: Mapped[str | None] = mapped_column(String(120))
