from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from municipal.shared.infrastructure.database import Base
from municipal.shared.infrastructure.tipos import Importe

ESQUEMA = "bancos"
TS = DateTime(timezone=True)


class ConfiguracionModel(Base):
    """Fila única (id = 1): días de tolerancia para proponer pares en la conciliación."""

    __tablename__ = "configuracion"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tolerancia_dias: Mapped[int] = mapped_column(Integer)
    tolerancia_importe: Mapped[Decimal] = mapped_column(Importe)  # parejas casi iguales
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class LibroModel(Base):
    """Apertura del libro banco de una cuenta: saldo según el banco a una fecha."""

    __tablename__ = "libro"
    __table_args__ = {"schema": ESQUEMA}

    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id"), primary_key=True
    )
    fecha_inicio: Mapped[date] = mapped_column(Date)
    saldo_inicial: Mapped[Decimal] = mapped_column(Importe)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class MovimientoModel(Base):
    __tablename__ = "movimiento"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id")
    )
    fecha: Mapped[date] = mapped_column(Date)
    tipo: Mapped[str] = mapped_column(String(30))
    sentido: Mapped[str] = mapped_column(String(10))
    importe: Mapped[Decimal] = mapped_column(Importe)  # siempre positivo; el sentido da el signo
    concepto: Mapped[str] = mapped_column(String(200))
    comprobante: Mapped[str] = mapped_column(String(40))
    origen: Mapped[str] = mapped_column(String(20))
    pago_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.pago.id")
    )
    deposito_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # caja.deposito
    par_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # transferencia
    grupo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.grupo.id")
    )  # conciliado con el extracto
    # Recaudación: el canal y, si el banco acredita el neto, el bruto de la liquidación.
    canal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.canal.id")
    )
    bruto: Mapped[Decimal | None] = mapped_column(Importe)
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class CanalModel(Base):
    """Canal de recaudación y cómo lo escribe el banco en el extracto (ver
    `domain/recaudacion.py`). Las frases van separadas por punto y coma."""

    __tablename__ = "canal"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80))
    frases_credito: Mapped[str] = mapped_column(String(500))
    frases_comision: Mapped[str] = mapped_column(String(500))
    frases_libro: Mapped[str] = mapped_column(String(500))
    acredita: Mapped[str] = mapped_column(String(10))
    # Cuánto descuenta la empresa, con IVA (solo si acredita el neto). Vacío: varía o no se sabe.
    porcentaje: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    # Porcentajes de la comisión que se debita aparte, sin IVA («1,15; 2,15»). Vacío: sin control.
    tasas_comision: Mapped[str] = mapped_column(String(60))
    orden: Mapped[int] = mapped_column(Integer)
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class ExtractoModel(Base):
    """Extracto del banco de un período, para conciliar."""

    __tablename__ = "extracto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id")
    )
    desde: Mapped[date] = mapped_column(Date)
    hasta: Mapped[date] = mapped_column(Date)
    saldo_inicial: Mapped[Decimal] = mapped_column(Importe)
    saldo_final: Mapped[Decimal] = mapped_column(Importe)
    cerrado: Mapped[bool] = mapped_column(Boolean)
    # Al cerrar se guarda el resultado, para poder reimprimirlo igual.
    saldo_libro: Mapped[Decimal | None] = mapped_column(Importe)
    ingresos_pendientes: Mapped[Decimal | None] = mapped_column(Importe)
    egresos_pendientes: Mapped[Decimal | None] = mapped_column(Importe)
    diferencias_canal: Mapped[Decimal | None] = mapped_column(Importe)
    cerrado_por: Mapped[str | None] = mapped_column(String(120))
    cerrado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class GrupoModel(Base):
    """Una conciliación: renglones del extracto y movimientos del libro que suman lo mismo.

    Uno con uno, uno con varios o varios con uno (nunca varios con varios). La excepción es un
    canal de recaudación conciliado por el total del mes (`canal_id`): varios con varios, con la
    `diferencia` libro − banco. Con `diferencia` y sin `canal_id` son las comisiones del banco del
    período (de todos los canales), que el libro del sistema anterior carga juntas más tarde.
    """

    __tablename__ = "grupo"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    extracto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.extracto.id")
    )
    automatico: Mapped[bool] = mapped_column(Boolean)
    conciliado_por: Mapped[str] = mapped_column(String(120))
    conciliado_en: Mapped[datetime] = mapped_column(TS)
    canal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.canal.id")
    )
    diferencia: Mapped[Decimal | None] = mapped_column(Importe)
    # La diferencia es la comisión que descontó la empresa del canal.
    es_comision: Mapped[bool] = mapped_column(Boolean, default=False)
    # Lista de diferencias (ver `domain/diferencias.py`). `revision`: este grupo resuelve otras
    # diferencias, y `resto` es lo que quedó sin explicar.
    revision: Mapped[str | None] = mapped_column(String(12))
    resto: Mapped[Decimal | None] = mapped_column(Importe)
    revisado_en_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.grupo.id")
    )
    nota: Mapped[str] = mapped_column(String(200), default="")
    # Conciliaciones que no son «banco contra libro» (ver `domain/especies.py`). Un cobro armado con
    # depósitos de varios períodos tiene un grupo en cada uno, con el mismo `cobro_id`.
    especie: Mapped[str | None] = mapped_column(String(12))
    cobro_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.grupo.id")
    )


class DepositoAnteriorModel(Base):
    """Depósito de una empresa de cobro anterior al comienzo del libro, tomado del extracto. Solo
    sirve para armar los cobros que el libro cargó después (ver `domain/cobros_armados.py`)."""

    __tablename__ = "deposito_anterior"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id")
    )
    canal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.canal.id")
    )
    fecha: Mapped[date] = mapped_column(Date)
    concepto: Mapped[str] = mapped_column(String(200))
    comprobante: Mapped[str] = mapped_column(String(40))
    importe: Mapped[Decimal] = mapped_column(Importe)
    grupo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.grupo.id")
    )
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class RenglonModel(Base):
    """Renglón del extracto. `grupo_id`: la conciliación en la que está (si está conciliado)."""

    __tablename__ = "renglon"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    extracto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.extracto.id")
    )
    orden: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    concepto: Mapped[str] = mapped_column(String(200))
    comprobante: Mapped[str] = mapped_column(String(40))
    importe: Mapped[Decimal] = mapped_column(Importe)  # con signo: + crédito, − débito
    grupo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.grupo.id")
    )


class PendienteModel(Base):
    """Partidas del libro que quedaron pendientes al cerrar la conciliación."""

    __tablename__ = "extracto_pendiente"
    __table_args__ = {"schema": ESQUEMA}

    extracto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.extracto.id"), primary_key=True
    )
    movimiento_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.movimiento.id"), primary_key=True
    )


class VinculoContableModel(Base):
    """Cuenta contable (patrimonial o partida) de una cuenta bancaria, un tipo de movimiento o una
    retención.

    `clave`: ``banco:<id>``, ``tipo:<tipo>`` o ``retencion:<id>`` (ver `domain/asientos.py`).
    """

    __tablename__ = "vinculo_contable"
    __table_args__ = {"schema": ESQUEMA}

    clave: Mapped[str] = mapped_column(String(80), primary_key=True)
    # Una cuenta patrimonial o una partida presupuestaria: una sola.
    cuenta_contable_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contabilidad.cuenta.id")
    )
    partida_codigo: Mapped[str | None] = mapped_column(
        String(11), ForeignKey("contabilidad.partida.codigo")
    )
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class CobroTarjetaModel(Base):
    """Lo cobrado con tarjeta en el día, por clase, ramo y marca (ver `domain/tarjetas.py`)."""

    __tablename__ = "cobro_tarjeta"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    fecha: Mapped[date] = mapped_column(Date)
    clase: Mapped[str] = mapped_column(String(10))
    ramo: Mapped[str] = mapped_column(String(20))
    tarjeta: Mapped[str] = mapped_column(String(40))
    importe: Mapped[Decimal] = mapped_column(Importe)
    detalle: Mapped[str] = mapped_column(String(200))
    caja_cobro_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("caja.cobro.id")
    )  # si nace de un recibo de la caja
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class LiquidacionTarjetaModel(Base):
    """Liquidación de la procesadora de tarjetas; `movimiento_id`: la acreditación en el libro."""

    __tablename__ = "liquidacion_tarjeta"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    numero: Mapped[str] = mapped_column(String(30))
    tarjeta: Mapped[str] = mapped_column(String(40))
    clase: Mapped[str] = mapped_column(String(10))
    fecha_operacion: Mapped[date] = mapped_column(Date)
    fecha_pago: Mapped[date] = mapped_column(Date)
    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id")
    )
    bruto: Mapped[Decimal] = mapped_column(Importe)
    arancel: Mapped[Decimal] = mapped_column(Importe)
    iva: Mapped[Decimal] = mapped_column(Importe)
    otros: Mapped[Decimal] = mapped_column(Importe)
    neto: Mapped[Decimal] = mapped_column(Importe)
    movimiento_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.movimiento.id")
    )
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class ColectorModel(Base):
    """Colector (cobrador): número del informe, nombre y porcentaje (ver `domain/colectores.py`)."""

    __tablename__ = "colector"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    numero: Mapped[int] = mapped_column(Integer)
    nombre: Mapped[str] = mapped_column(String(120))
    porcentaje: Mapped[Decimal] = mapped_column(Importe)
    activo: Mapped[bool] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))


class RendicionColectorModel(Base):
    """Lo que un colector entregó un día, de un ramo, por una vía. `movimiento_id`: el ingreso
    en el libro banco cuando lo depositó o transfirió a una cuenta del municipio."""

    __tablename__ = "rendicion_colector"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    colector_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.colector.id")
    )
    fecha: Mapped[date] = mapped_column(Date)
    ramo: Mapped[str] = mapped_column(String(20))
    destino: Mapped[str] = mapped_column(String(20))
    cuenta_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id")
    )
    movimiento_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.movimiento.id")
    )
    importe: Mapped[Decimal] = mapped_column(Importe)
    porcentaje: Mapped[Decimal] = mapped_column(Importe)
    comision: Mapped[Decimal] = mapped_column(Importe)
    detalle: Mapped[str] = mapped_column(String(300))
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class ParteModel(Base):
    """Parte de Tesorería de un día: transferencias o QR que entran a una cuenta (ver
    `domain/parte.py`)."""

    __tablename__ = "parte"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    fecha: Mapped[date] = mapped_column(Date)
    cuenta_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tesoreria.cuenta.id")
    )
    medio: Mapped[str] = mapped_column(String(20))
    detalle: Mapped[str] = mapped_column(String(200))
    anulado: Mapped[bool] = mapped_column(Boolean)
    motivo_anulacion: Mapped[str] = mapped_column(Text)
    anulado_por: Mapped[str | None] = mapped_column(String(120))
    anulado_en: Mapped[datetime | None] = mapped_column(TS)
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)
    actualizado_por: Mapped[str] = mapped_column(String(120))
    actualizado_en: Mapped[datetime] = mapped_column(TS)


class ParteRamoModel(Base):
    """Importe de un ramo en el parte."""

    __tablename__ = "parte_ramo"
    __table_args__ = {"schema": ESQUEMA}

    parte_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.parte.id"), primary_key=True
    )
    ramo: Mapped[str] = mapped_column(String(20), primary_key=True)
    importe: Mapped[Decimal] = mapped_column(Importe)


class ParteMovimientoModel(Base):
    """Crédito del libro banco confirmado en un parte."""

    __tablename__ = "parte_movimiento"
    __table_args__ = {"schema": ESQUEMA}

    movimiento_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.movimiento.id"), primary_key=True
    )
    parte_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.parte.id")
    )
    creado_por: Mapped[str] = mapped_column(String(120))
    creado_en: Mapped[datetime] = mapped_column(TS)


class CorreoConfigModel(Base):
    """Buzón IMAP de las liquidaciones (una sola fila). La contraseña va cifrada."""

    __tablename__ = "correo_config"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    servidor: Mapped[str] = mapped_column(String(200))
    puerto: Mapped[int] = mapped_column(Integer)
    usuario: Mapped[str] = mapped_column(String(200))
    clave_cifrada: Mapped[str] = mapped_column(Text)
    carpeta: Mapped[str] = mapped_column(Text)  # una carpeta por renglón
    frases: Mapped[str] = mapped_column(Text)
    hora: Mapped[time] = mapped_column(Time)
    activo: Mapped[bool] = mapped_column(Boolean)
    uidvalidity: Mapped[int | None] = mapped_column(BigInteger)
    ultimo_uid: Mapped[int | None] = mapped_column(BigInteger)
    ultima_lectura_en: Mapped[datetime | None] = mapped_column(TS)
    ultimo_dia_programado: Mapped[date | None] = mapped_column(Date)
    ultimo_resultado: Mapped[str] = mapped_column(Text)
    ultimo_ok: Mapped[bool | None] = mapped_column(Boolean)
    actualizado_en: Mapped[datetime | None] = mapped_column(TS)
    actualizado_por: Mapped[str | None] = mapped_column(String(120))


class CorreoMensajeModel(Base):
    """Correo traído del buzón, para revisar en la bandeja de liquidaciones."""

    __tablename__ = "correo_mensaje"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(300))
    uid: Mapped[int] = mapped_column(BigInteger)
    carpeta: Mapped[str] = mapped_column(String(100))
    remitente: Mapped[str] = mapped_column(String(300))
    asunto: Mapped[str] = mapped_column(String(500))
    recibido_en: Mapped[datetime | None] = mapped_column(TS)
    texto: Mapped[str] = mapped_column(Text)
    omitidos: Mapped[str] = mapped_column(Text)
    estado: Mapped[str] = mapped_column(String(20))
    nota: Mapped[str] = mapped_column(String(500))
    leido_en: Mapped[datetime] = mapped_column(TS)
    revisado_por: Mapped[str | None] = mapped_column(String(120))
    revisado_en: Mapped[datetime | None] = mapped_column(TS)


class CorreoCarpetaModel(Base):
    """Hasta dónde se leyó cada carpeta del buzón."""

    __tablename__ = "correo_carpeta"
    __table_args__ = {"schema": ESQUEMA}

    nombre: Mapped[str] = mapped_column(String(100), primary_key=True)
    uidvalidity: Mapped[int | None] = mapped_column(BigInteger)
    ultimo_uid: Mapped[int | None] = mapped_column(BigInteger)


class CorreoAdjuntoModel(Base):
    """Adjunto de un correo de la bandeja."""

    __tablename__ = "correo_adjunto"
    __table_args__ = {"schema": ESQUEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    mensaje_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{ESQUEMA}.correo_mensaje.id", ondelete="CASCADE")
    )
    nombre: Mapped[str] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(100))
    tamanio: Mapped[int] = mapped_column(Integer)
    contenido: Mapped[bytes] = mapped_column(LargeBinary)
