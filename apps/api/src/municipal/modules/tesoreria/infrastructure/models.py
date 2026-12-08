from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = "tesoreria"
TS = DateTime(timezone=True)
Alicuota = Numeric(7, 4, asdecimal=True)


class ConfiguracionModel(Base):
    """Oficina de Tesorería y datos del municipio como agente de retención (fila única, id = 1)."""

    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    oficina_tesoreria: Mapped[str] = mapped_column(String(12))
    cuit_agente: Mapped[str] = mapped_column(String(11))  # vacío hasta que Tesorería lo cargue
    inscripcion_agente: Mapped[str] = mapped_column(String(40))  # n.º de agente (DGR)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class NumeradorModel(Base):
    """Último número usado por año: `orden_pago` (Contaduría) y `certificado` (Tesorería)."""

    __tablename__ = "numerador"
    __table_args__ = {"schema": ESQUEMA}

    tipo: Mapped[str] = mapped_column(String(20), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ultimo: Mapped[int] = mapped_column(Integer)


class CuentaModel(Base):
    """Cuenta bancaria del municipio desde la que Tesorería paga."""

    __tablename__ = "cuenta"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    banco: Mapped[str] = mapped_column(String(80))
    numero: Mapped[str] = mapped_column(String(40))
    denominacion: Mapped[str] = mapped_column(String(120))
    activa: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class TipoRetencionModel(Base):
    """Retención que practica Tesorería al pagar: la carga Tesorería, no viene en el código.

    La alícuota, el mínimo y la base están en sus versiones por vigencia (`VersionRetencionModel`).
    """

    __tablename__ = "tipo_retencion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True)
    organismo: Mapped[str] = mapped_column(String(120))
    activa: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class VersionRetencionModel(Base):
    """Parámetros de una retención en un período: desde un día y hasta otro (o sin fin)."""

    __tablename__ = "retencion_version"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tipo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.tipo_retencion.id")
    )
    desde: Mapped[date] = mapped_column(Date)
    hasta: Mapped[date | None] = mapped_column(Date)
    norma: Mapped[str] = mapped_column(String(200))
    observaciones: Mapped[str] = mapped_column(Text)
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)
    actualizada_por: Mapped[str] = mapped_column(String(120))
    actualizada_en: Mapped[datetime] = mapped_column(TS)


class CondicionRetencionModel(Base):
    """Condición del proveedor que distingue una retención (por ejemplo, inscripto o no)."""

    __tablename__ = "retencion_condicion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tipo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.tipo_retencion.id")
    )
    nombre: Mapped[str] = mapped_column(String(160))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class ConceptoRetencionModel(Base):
    """Concepto de una retención (en Ganancias, con su código de régimen; por ejemplo, 78)."""

    __tablename__ = "retencion_concepto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tipo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.tipo_retencion.id")
    )
    codigo: Mapped[str] = mapped_column(String(20))
    nombre: Mapped[str] = mapped_column(String(160))
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class ReglaRetencionModel(Base):
    """Cómo se calcula, en una versión, para un concepto y una condición."""

    __tablename__ = "retencion_regla"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_version.id")
    )
    concepto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_concepto.id")
    )
    condicion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_condicion.id")
    )
    modo: Mapped[str] = mapped_column(String(12))  # Modo
    alicuota: Mapped[Decimal | None] = mapped_column(Alicuota)
    minimo_no_sujeto: Mapped[Decimal] = mapped_column(Importe)
    minimo_retencion: Mapped[Decimal] = mapped_column(Importe)
    tope: Mapped[Decimal | None] = mapped_column(Importe)
    acumula: Mapped[bool] = mapped_column(Boolean)  # False: pago por pago
    base_minima: Mapped[Decimal] = mapped_column(Importe)  # por pago
    umbral_mensual: Mapped[Decimal] = mapped_column(Importe)
    base: Mapped[str] = mapped_column(String(12))  # BaseCalculo
    actualizado_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class TramoRetencionModel(Base):
    __tablename__ = "retencion_tramo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    regla_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_regla.id", ondelete="CASCADE")
    )
    desde: Mapped[Decimal] = mapped_column(Importe)
    hasta: Mapped[Decimal | None] = mapped_column(Importe)
    fijo: Mapped[Decimal] = mapped_column(Importe)
    porcentaje: Mapped[Decimal] = mapped_column(Alicuota)


class ProveedorRetencionModel(Base):
    """Condición y concepto habitual de un proveedor en una retención."""

    __tablename__ = "proveedor_retencion"
    __table_args__ = {"schema": ESQUEMA}

    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id"), primary_key=True
    )
    tipo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.tipo_retencion.id"), primary_key=True
    )
    condicion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_condicion.id")
    )
    concepto_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_concepto.id")
    )
    actualizado_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class ExclusionRetencionModel(Base):
    """Certificado de exclusión o de no retención de un proveedor, con su vigencia."""

    __tablename__ = "retencion_exclusion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    tipo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.tipo_retencion.id")
    )
    numero: Mapped[str] = mapped_column(String(60))
    porcentaje: Mapped[Decimal] = mapped_column(Alicuota)
    desde: Mapped[date] = mapped_column(Date)
    hasta: Mapped[date | None] = mapped_column(Date)
    observaciones: Mapped[str] = mapped_column(Text)
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)


class OrdenPagoModel(Base):
    __tablename__ = "orden_pago"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    anio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    vencimiento: Mapped[date | None] = mapped_column(Date)  # de la obligación
    expediente_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("expedientes.expediente.id")
    )
    preventiva_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gasto.preventiva.id")
    )
    compromiso_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gasto.compromiso.id")
    )
    importe: Mapped[Decimal] = mapped_column(Importe)
    texto: Mapped[str] = mapped_column(Text)
    anulada: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulada_por: Mapped[str | None] = mapped_column(String(120))
    anulada_en: Mapped[datetime | None] = mapped_column(TS)
    creada_por: Mapped[str] = mapped_column(String(120))
    creada_en: Mapped[datetime] = mapped_column(TS)


class LineaOrdenModel(Base):
    """Un beneficiario de la orden de pago: una factura del compromiso."""

    __tablename__ = "orden_pago_linea"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    orden_pago_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.orden_pago.id")
    )
    factura_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gasto.factura.id")
    )
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    proveedor_nombre: Mapped[str] = mapped_column(String(200))
    medio: Mapped[str] = mapped_column(String(20))
    importe: Mapped[Decimal] = mapped_column(Importe)


class PagoModel(Base):
    """Lo que Tesorería pagó a un beneficiario, con su recibo. Uno vigente por renglón."""

    __tablename__ = "pago"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    linea_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.orden_pago_linea.id")
    )
    orden_pago_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.orden_pago.id")
    )
    proveedor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proveedores.proveedor.id")
    )
    fecha: Mapped[date] = mapped_column(Date)
    medio: Mapped[str] = mapped_column(String(20))
    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.cuenta.id")
    )
    comprobante: Mapped[str] = mapped_column(String(40))
    importe: Mapped[Decimal] = mapped_column(Importe)  # bruto: lo que manda la orden
    # Importe sin IVA de la factura: solo si alguna versión de retención lo necesitó.
    importe_sin_iva: Mapped[Decimal | None] = mapped_column(Importe)
    retenciones: Mapped[Decimal] = mapped_column(Importe)
    neto: Mapped[Decimal] = mapped_column(Importe)
    recibo_numero: Mapped[str] = mapped_column(String(40))  # vacío hasta que llega
    recibo_fecha: Mapped[date | None] = mapped_column(Date)
    recibo_por: Mapped[str | None] = mapped_column(String(120))
    recibo_en: Mapped[datetime | None] = mapped_column(TS)
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class RetencionModel(Base):
    """Retención practicada en un pago, con su certificado (si el importe es mayor que cero)."""

    __tablename__ = "retencion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pago_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.pago.id"))
    tipo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.tipo_retencion.id")
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_version.id")
    )
    # Copia de la retención como estaba al pagar (la configuración puede cambiar después).
    base_calculo: Mapped[str] = mapped_column(String(12))
    tipo_nombre: Mapped[str] = mapped_column(String(120))
    organismo: Mapped[str] = mapped_column(String(120))
    concepto_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_concepto.id")
    )
    condicion_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.retencion_condicion.id")
    )
    concepto_nombre: Mapped[str] = mapped_column(String(200))
    condicion_nombre: Mapped[str] = mapped_column(String(160))
    modo: Mapped[str] = mapped_column(String(12))
    alicuota: Mapped[Decimal | None] = mapped_column(Alicuota)  # sin alícuota única si es escala
    minimo_mensual: Mapped[Decimal] = mapped_column(Importe)  # monto no sujeto
    minimo_retencion: Mapped[Decimal] = mapped_column(Importe)
    tope: Mapped[Decimal | None] = mapped_column(Importe)
    acumula: Mapped[bool] = mapped_column(Boolean)
    base_minima: Mapped[Decimal] = mapped_column(Importe)
    umbral_mensual: Mapped[Decimal] = mapped_column(Importe)
    exclusion: Mapped[Decimal] = mapped_column(Alicuota)  # porcentaje del certificado
    detalle: Mapped[str] = mapped_column(Text)  # la cuenta, en palabras
    base: Mapped[Decimal] = mapped_column(Importe)
    acumulado_previo: Mapped[Decimal] = mapped_column(Importe)
    retenido_previo: Mapped[Decimal] = mapped_column(Importe)
    calculado: Mapped[Decimal] = mapped_column(Importe)
    importe: Mapped[Decimal] = mapped_column(Importe)
    motivo_ajuste: Mapped[str] = mapped_column(Text)  # obligatorio si importe ≠ calculado
    anio: Mapped[int] = mapped_column(Integer)
    certificado: Mapped[int | None] = mapped_column(Integer)
