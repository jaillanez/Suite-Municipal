"""API de Bancos: libro banco por cuenta y conciliación con el extracto.

Los permisos se controlan en `servicio` y `conciliacion`; acá solo se traducen sus errores. Los
importes viajan como texto decimal (nunca float).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.bancos.application import (
    armados,
    canales,
    colectores,
    conciliacion,
    contable,
    parte,
    servicio,
    tarjetas,
)
from municipal.modules.bancos.application.comision_lotes import ComisionLote
from municipal.modules.bancos.application.servicio import NoExiste, SinPermisoBancos
from municipal.modules.bancos.domain import exportar_libro
from municipal.modules.bancos.domain.asientos import Asiento
from municipal.modules.bancos.domain.colectores import ETIQUETA_DESTINO, Destino
from municipal.modules.bancos.domain.parte import ETIQUETA_MEDIO, Medio
from municipal.modules.bancos.domain.recaudacion import ETIQUETA_ACREDITA, Acredita
from municipal.modules.bancos.domain.reglas import (
    ETIQUETA_TIPO,
    SENTIDO,
    TIPOS_MANUALES,
    BancoInvalido,
    Sentido,
    Tipo,
    con_signo,
    sugerir_tipo,
    transferencia_propia,
)
from municipal.modules.bancos.domain.tarjetas import (
    ETIQUETA_CLASE,
    ETIQUETA_RAMO,
    ClaseTarjeta,
    Ramo,
)
from municipal.modules.bancos.infrastructure.models import (
    CanalModel,
    ColectorModel,
    ExtractoModel,
    MovimientoModel,
)
from municipal.modules.contabilidad.application import diario
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _hoy
from municipal.modules.identidad.api.deps import ActorDep
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.tiempo import ahora_local
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/bancos", tags=["bancos"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ERRORES = (NoExiste, SinPermisoBancos, BancoInvalido)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoBancos):
        return HTTPException(403, str(exc))
    return HTTPException(422, str(exc))


def _nombre(c: CuentaModel) -> str:
    return f"{c.banco} n.º {c.numero}"


# --- Acceso, tipos y configuración -------------------------------------------------------------


class OpcionOut(BaseModel):
    valor: str
    etiqueta: str
    sentido: str


class AccesoOut(BaseModel):
    ve: bool
    opera: bool
    administra: bool
    vincula: bool
    tolerancia_dias: int
    tolerancia_importe: Decimal
    tipos_manuales: list[OpcionOut]
    tipos_desde_renglon: dict[str, list[OpcionOut]]


def _opcion(t: Tipo) -> OpcionOut:
    return OpcionOut(valor=t.value, etiqueta=ETIQUETA_TIPO[t], sentido=SENTIDO[t].value)


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await servicio.acceso(session, alcance)
    cfg = await servicio.configuracion(session)
    return AccesoOut(
        ve=a.ve,
        opera=a.opera,
        administra=a.administra,
        vincula=a.vincula,
        tolerancia_dias=cfg.tolerancia_dias,
        tolerancia_importe=cfg.tolerancia_importe,
        tipos_manuales=[_opcion(t) for t in TIPOS_MANUALES],
        tipos_desde_renglon={
            s.value: [_opcion(t) for t in tipos]
            for s, tipos in conciliacion.TIPOS_DESDE_RENGLON.items()
        },
    )


class ToleranciaIn(BaseModel):
    tolerancia_dias: int
    tolerancia_importe: str | None = Field(default=None, max_length=40)


@router.put("/configuracion", response_model=AccesoOut)
async def configurar(cuerpo: ToleranciaIn, alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    try:
        await servicio.fijar_tolerancia(
            session, alcance, cuerpo.tolerancia_dias, cuerpo.tolerancia_importe
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await acceso(alcance, session)


# --- Cuentas y libro ---------------------------------------------------------------------------


class PeriodoAbiertoOut(BaseModel):
    id: uuid.UUID
    desde: date
    hasta: date


def _periodos(extractos: list[ExtractoModel]) -> list[PeriodoAbiertoOut]:
    return [PeriodoAbiertoOut(id=e.id, desde=e.desde, hasta=e.hasta) for e in extractos]


class CuentaOut(BaseModel):
    id: uuid.UUID
    banco: str
    numero: str
    denominacion: str
    activa: bool
    libro_abierto: bool
    fecha_inicio: date | None
    saldo_inicial: Decimal | None
    saldo: Decimal | None
    cheques_sin_debitar: int
    importe_cheques_sin_debitar: Decimal
    conciliaciones_abiertas: list[PeriodoAbiertoOut]
    conciliada_hasta: date | None


@router.get("/cuentas", response_model=list[CuentaOut])
async def cuentas(alcance: AlcanceDep, session: SessionDep) -> list[CuentaOut]:
    try:
        filas = await servicio.cuentas(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        CuentaOut(
            id=f.cuenta.id,
            banco=f.cuenta.banco,
            numero=f.cuenta.numero,
            denominacion=f.cuenta.denominacion,
            activa=f.cuenta.activa,
            libro_abierto=f.libro is not None,
            fecha_inicio=f.libro.fecha_inicio if f.libro else None,
            saldo_inicial=f.libro.saldo_inicial if f.libro else None,
            saldo=f.saldo,
            cheques_sin_debitar=f.cheques_sin_debitar,
            importe_cheques_sin_debitar=f.importe_cheques_sin_debitar,
            conciliaciones_abiertas=_periodos(f.extractos_abiertos),
            conciliada_hasta=f.conciliada_hasta,
        )
        for f in filas
    ]


class LibroIn(BaseModel):
    fecha_inicio: date
    saldo_inicial: str = Field(max_length=40)


@router.put("/cuentas/{id_cuenta}/libro", status_code=204)
async def abrir_libro(
    id_cuenta: uuid.UUID, cuerpo: LibroIn, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        await servicio.abrir_libro(
            session,
            alcance,
            id_cuenta,
            fecha_inicio=cuerpo.fecha_inicio,
            saldo_inicial=cuerpo.saldo_inicial,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


class MovimientoOut(BaseModel):
    id: uuid.UUID
    fecha: date
    tipo: str
    tipo_etiqueta: str
    sentido: str
    importe: Decimal
    importe_con_signo: Decimal
    concepto: str
    comprobante: str
    origen: str
    anulado: bool
    motivo_anulacion: str
    conciliado: bool
    saldo: Decimal | None
    creado_por: str
    anulable: bool  # cargado en Bancos (no un pago ni un depósito de caja)
    canal_id: uuid.UUID | None = None  # recaudación por canal y sus comisiones
    bruto: Decimal | None = None  # bruto de la liquidación (recaudación que acredita el neto)


def _movimiento(
    m: MovimientoModel, *, saldo: Decimal | None = None, conciliado: bool = False
) -> MovimientoOut:
    return MovimientoOut(
        id=m.id,
        fecha=m.fecha,
        tipo=m.tipo,
        tipo_etiqueta=ETIQUETA_TIPO[Tipo(m.tipo)],
        sentido=m.sentido,
        importe=m.importe,
        importe_con_signo=con_signo(m.sentido, m.importe),
        concepto=m.concepto,
        comprobante=m.comprobante,
        origen=m.origen,
        anulado=m.anulado,
        motivo_anulacion=m.motivo_anulacion,
        conciliado=conciliado,
        saldo=saldo,
        creado_por=m.creado_por,
        anulable=not m.anulado and not conciliado and m.origen not in ("pago", "caja", "colector"),
        canal_id=m.canal_id,
        bruto=m.bruto,
    )


class LibroOut(BaseModel):
    cuenta_id: uuid.UUID
    cuenta: str
    denominacion: str
    activa: bool
    libro_abierto: bool
    fecha_inicio: date | None
    saldo_inicial: Decimal | None
    desde: date
    hasta: date
    saldo_anterior: Decimal | None
    saldo_final: Decimal | None
    ingresos: Decimal
    egresos: Decimal
    movimientos: list[MovimientoOut]


@router.get("/cuentas/{id_cuenta}/libro", response_model=LibroOut)
async def libro(
    id_cuenta: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date | None, Query()] = None,
    hasta: Annotated[date | None, Query()] = None,
) -> LibroOut:
    hoy = _hoy()
    hasta = hasta or hoy
    desde = desde or hasta.replace(day=1)
    try:
        lib = await servicio.libro(session, alcance, id_cuenta, desde=desde, hasta=hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return LibroOut(
        cuenta_id=lib.cuenta.id,
        cuenta=_nombre(lib.cuenta),
        denominacion=lib.cuenta.denominacion,
        activa=lib.cuenta.activa,
        libro_abierto=lib.libro is not None,
        fecha_inicio=lib.libro.fecha_inicio if lib.libro else None,
        saldo_inicial=lib.libro.saldo_inicial if lib.libro else None,
        desde=lib.desde,
        hasta=lib.hasta,
        saldo_anterior=lib.saldo_anterior,
        saldo_final=lib.saldo_final,
        ingresos=lib.ingresos,
        egresos=lib.egresos,
        movimientos=[
            _movimiento(f.movimiento, saldo=f.saldo, conciliado=f.conciliado) for f in lib.filas
        ],
    )


@router.get("/cuentas/{id_cuenta}/libro/descargar")
async def descargar_libro(
    id_cuenta: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    formato: Annotated[str, Query(pattern="^(xlsx|pdf)$")],
    desde: Annotated[date | None, Query()] = None,
    hasta: Annotated[date | None, Query()] = None,
    texto: Annotated[str, Query(max_length=100)] = "",
    tipo: Annotated[str, Query(max_length=100)] = "",
    estado: Annotated[str, Query(max_length=20)] = "",
    importe: Annotated[str, Query(max_length=30)] = "",
) -> Response:
    """El libro banco en Excel o PDF, con el período y los filtros de la pantalla."""
    hoy = _hoy()
    hasta = hasta or hoy
    desde = desde or hasta.replace(day=1)
    try:
        lib = await servicio.libro(session, alcance, id_cuenta, desde=desde, hasta=hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    filtro = exportar_libro.Filtro(
        texto=texto,
        tipo=tipo,
        estado=estado if estado in exportar_libro.ESTADOS else "",
        importe=importe,
    )
    renglones = [
        exportar_libro.Renglon(
            fecha=f.movimiento.fecha,
            concepto=f.movimiento.concepto,
            comprobante=f.movimiento.comprobante,
            tipo_etiqueta=ETIQUETA_TIPO[Tipo(f.movimiento.tipo)],
            ingreso=f.movimiento.sentido == Sentido.INGRESO.value,
            importe=f.movimiento.importe,
            saldo=f.saldo,
            conciliado=f.conciliado,
            anulado=f.movimiento.anulado,
            motivo_anulacion=f.movimiento.motivo_anulacion,
        )
        for f in lib.filas
    ]
    datos = exportar_libro.LibroParaDescargar(
        cuenta=_nombre(lib.cuenta),
        denominacion=lib.cuenta.denominacion,
        desde=lib.desde,
        hasta=lib.hasta,
        saldo_anterior=lib.saldo_anterior,
        ingresos=lib.ingresos,
        egresos=lib.egresos,
        saldo_final=lib.saldo_final,
        renglones=exportar_libro.filtrar(renglones, filtro),
        filtro=filtro,
        generado=ahora_local(get_settings().municipio_timezone),
    )
    if formato == "xlsx":
        contenido = exportar_libro.libro_xlsx(datos)
        tipo_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        contenido = exportar_libro.libro_pdf(datos)
        tipo_mime = "application/pdf"
    return Response(
        content=contenido,
        media_type=tipo_mime,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{exportar_libro.nombre_archivo(datos, formato)}"'
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


class MovimientoIn(BaseModel):
    tipo: str = Field(max_length=40)
    fecha: date
    importe: str = Field(max_length=40)
    concepto: str = Field(max_length=400)
    comprobante: str = Field(default="", max_length=80)


class LibroAnteriorIn(BaseModel):
    """El Excel del libro banco que exporta el sistema anterior, en base64 (.xlsx o .xls)."""

    xlsx: str = Field(max_length=7_000_000)  # hasta 5 MB


class LibroImportadoOut(BaseModel):
    importados: int
    repetidos: int
    ingresos: Decimal
    egresos: Decimal


@router.post("/cuentas/{id_cuenta}/libro/importar", response_model=LibroImportadoOut)
async def importar_libro(
    id_cuenta: uuid.UUID, cuerpo: LibroAnteriorIn, alcance: AlcanceDep, session: SessionDep
) -> LibroImportadoOut:
    try:
        r = await servicio.importar_libro(session, alcance, id_cuenta, xlsx=cuerpo.xlsx)
    except ERRORES as exc:
        raise _error(exc) from exc
    return LibroImportadoOut(
        importados=r.importados, repetidos=r.repetidos, ingresos=r.ingresos, egresos=r.egresos
    )


@router.post("/cuentas/{id_cuenta}/movimientos", response_model=MovimientoOut, status_code=201)
async def registrar(
    id_cuenta: uuid.UUID, cuerpo: MovimientoIn, alcance: AlcanceDep, session: SessionDep
) -> MovimientoOut:
    try:
        m = await servicio.registrar(session, alcance, id_cuenta, **cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return _movimiento(m)


class TransferenciaIn(BaseModel):
    origen: uuid.UUID
    destino: uuid.UUID
    fecha: date
    importe: str = Field(max_length=40)
    concepto: str = Field(default="", max_length=400)
    comprobante: str = Field(default="", max_length=80)


@router.post("/transferencias", response_model=list[MovimientoOut], status_code=201)
async def transferir(
    cuerpo: TransferenciaIn, alcance: AlcanceDep, session: SessionDep
) -> list[MovimientoOut]:
    try:
        sale, entra = await servicio.transferir(session, alcance, **cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return [_movimiento(sale), _movimiento(entra)]


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)


@router.post("/movimientos/{id_movimiento}/anular", response_model=MovimientoOut)
async def anular(
    id_movimiento: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> MovimientoOut:
    try:
        m = await servicio.anular(session, alcance, id_movimiento, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return _movimiento(m)


# --- Conciliación ------------------------------------------------------------------------------


class ExtractoBreveOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    cuenta: str
    desde: date
    hasta: date
    saldo_inicial: Decimal
    saldo_final: Decimal
    cerrado: bool
    renglones: int
    sueltos: int
    cerrado_por: str | None


@router.get("/conciliaciones", response_model=list[ExtractoBreveOut])
async def conciliaciones(
    alcance: AlcanceDep,
    session: SessionDep,
    cuenta: Annotated[uuid.UUID | None, Query()] = None,
) -> list[ExtractoBreveOut]:
    try:
        filas = await conciliacion.listar(session, alcance, id_cuenta=cuenta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        ExtractoBreveOut(
            id=f.extracto.id,
            cuenta_id=f.cuenta.id,
            cuenta=_nombre(f.cuenta),
            desde=f.extracto.desde,
            hasta=f.extracto.hasta,
            saldo_inicial=f.extracto.saldo_inicial,
            saldo_final=f.extracto.saldo_final,
            cerrado=f.extracto.cerrado,
            renglones=f.renglones,
            sueltos=f.sueltos,
            cerrado_por=f.extracto.cerrado_por,
        )
        for f in filas
    ]


class ExtractoIn(BaseModel):
    cuenta_id: uuid.UUID
    desde: date
    hasta: date
    saldo_inicial: str = Field(max_length=40)
    saldo_final: str = Field(max_length=40)


class Creado(BaseModel):
    id: uuid.UUID


@router.post("/conciliaciones", response_model=Creado, status_code=201)
async def crear(cuerpo: ExtractoIn, alcance: AlcanceDep, session: SessionDep) -> Creado:
    try:
        e = await conciliacion.crear(
            session,
            alcance,
            id_cuenta=cuerpo.cuenta_id,
            desde=cuerpo.desde,
            hasta=cuerpo.hasta,
            saldo_inicial=cuerpo.saldo_inicial,
            saldo_final=cuerpo.saldo_final,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return Creado(id=e.id)


class ComisionLoteOut(BaseModel):
    """La comisión que el banco debitó aparte y de qué depósito es (ver `domain/comision_lotes`)."""

    importe: Decimal  # sin IVA
    iva: Decimal
    lotes: int  # cuántos depósitos junta; 0 si no se reconoce
    total_lotes: Decimal
    tasa: Decimal | None
    esperada: Decimal | None
    coincide: bool


def _comision_lote(x: ComisionLote | None) -> ComisionLoteOut | None:
    if x is None:
        return None
    return ComisionLoteOut(
        importe=x.importe,
        iva=x.iva,
        lotes=len(x.lotes),
        total_lotes=x.total_lotes,
        tasa=x.tasa,
        esperada=x.esperada,
        coincide=x.coincide,
    )


class RenglonOut(BaseModel):
    id: uuid.UUID
    fecha: date
    concepto: str
    comprobante: str
    importe: Decimal
    # Conciliación: el grupo con sus movimientos del libro (vacío si está suelto). Si el grupo
    # tiene varios renglones, cada uno muestra los mismos movimientos.
    grupo_id: uuid.UUID | None
    automatico: bool
    conciliado_por: str | None
    movimientos: list[MovimientoOut]
    renglones_del_grupo: int
    candidatos: list[MovimientoOut]
    # Para registrar en el libro lo que el banco tiene y el libro no.
    tipo_sugerido: str | None
    transferencia_propia: bool
    canal_id: uuid.UUID | None = None  # canal de recaudación reconocido en el concepto
    canal: str | None = None
    # Si el grupo es un canal conciliado por el total del mes: su nombre y la diferencia
    # libro − banco (los movimientos no se repiten en cada renglón).
    canal_del_grupo: str = ""
    diferencia_del_grupo: Decimal | None = None
    es_comision: bool = False  # esa diferencia es la comisión que descontó la empresa
    en_un_cobro: bool = False  # es parte de un cobro armado con varios depósitos
    # Pistas (solo si está suelto): lo más parecido del libro y lo del canal ese día.
    parecido: MovimientoOut | None = None
    diferencia_parecido: Decimal | None = None  # banco − libro
    dia: DiaCanalOut | None = None
    comision: ComisionLoteOut | None = None  # la que debitó el banco por ese depósito
    primero_del_dia: bool = False


class DiaCanalOut(BaseModel):
    canal_id: uuid.UUID
    canal: str
    fecha: date
    renglones: int
    total_banco: Decimal
    movimientos: int
    total_libro: Decimal
    diferencia: Decimal  # libro − banco


class PistaLibroOut(BaseModel):
    movimiento_id: uuid.UUID
    parecido_renglon_id: uuid.UUID | None = None
    parecido_fecha: date | None = None
    parecido_concepto: str = ""
    parecido_importe: Decimal | None = None
    diferencia_parecido: Decimal | None = None  # banco − libro
    dia: DiaCanalOut | None = None


def _dia(d: conciliacion.DiaCanal | None) -> DiaCanalOut | None:
    if d is None:
        return None
    return DiaCanalOut(
        canal_id=d.canal_id,
        canal=d.nombre,
        fecha=d.fecha,
        renglones=d.renglones,
        total_banco=d.total_banco,
        movimientos=d.movimientos,
        total_libro=d.total_libro,
        diferencia=d.diferencia,
    )


class CasiIgualOut(BaseModel):
    renglon_id: uuid.UUID
    fecha: date
    concepto_banco: str
    importe_banco: Decimal
    movimiento_id: uuid.UUID
    concepto_libro: str
    importe_libro: Decimal  # con signo, como el banco
    diferencia: Decimal  # banco − libro


class CanalDelMesOut(BaseModel):
    canal_id: uuid.UUID
    nombre: str
    renglones: int
    total_banco: Decimal
    movimientos: int
    total_libro: Decimal
    diferencia: Decimal  # libro − banco de este mes
    diferencia_anterior: Decimal  # acumulada de los meses anteriores


class ResumenOut(BaseModel):
    saldo_libro: Decimal
    ingresos_pendientes: Decimal
    egresos_pendientes: Decimal
    saldo_ajustado: Decimal
    saldo_extracto: Decimal
    diferencia: Decimal
    renglones_extracto: Decimal
    extracto_cuadra: bool
    concilia: bool
    diferencias_canal: Decimal = Decimal("0.00")


class AdjuntoLiquidacionOut(BaseModel):
    id: uuid.UUID
    nombre: str
    tipo: str


class LiquidacionCanalOut(BaseModel):
    canal_id: uuid.UUID
    mensaje_id: uuid.UUID
    asunto: str
    recibido_en: datetime | None
    adjuntos: list[AdjuntoLiquidacionOut]
    texto: str


class HuecoOut(BaseModel):
    desde: date
    hasta: date


class DetalleOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    cuenta: str
    denominacion: str
    fecha_inicio_libro: date
    desde: date
    hasta: date
    saldo_inicial: Decimal
    saldo_final: Decimal
    cerrado: bool
    cerrado_por: str | None
    cerrado_en: str | None
    creado_por: str
    tolerancia_dias: int
    puede_operar: bool
    renglones: list[RenglonOut]
    pendientes: list[MovimientoOut]
    resumen: ResumenOut
    tolerancia_importe: Decimal = Decimal("1.00")
    libro_importado: bool = False  # «Registrar recaudación» duplicaría los cobros
    casi_iguales: list[CasiIgualOut] = []
    canales_mes: list[CanalDelMesOut] = []
    pistas_libro: list[PistaLibroOut] = []
    canal_libro: dict[uuid.UUID, uuid.UUID] = {}
    liquidaciones: list[LiquidacionCanalOut] = []
    conciliados_despues: list[MovimientoOut] = []
    abiertos_antes: list[PeriodoAbiertoOut] = []
    huecos_antes: list[HuecoOut] = []
    puede_corregir_libro: bool = False
    saldo_inicial_libro: Decimal


def _sugerido(concepto: str, importe: Decimal, cuit: str) -> str | None:
    t = sugerir_tipo(concepto, importe, cuit)
    return t.value if t else None


async def _detalle(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> DetalleOut:
    try:
        d = await conciliacion.detalle(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    e = d.extracto
    r = d.resumen
    return DetalleOut(
        id=e.id,
        cuenta_id=d.cuenta.id,
        cuenta=_nombre(d.cuenta),
        denominacion=d.cuenta.denominacion,
        fecha_inicio_libro=d.libro.fecha_inicio,
        desde=e.desde,
        hasta=e.hasta,
        saldo_inicial=e.saldo_inicial,
        saldo_final=e.saldo_final,
        cerrado=e.cerrado,
        cerrado_por=e.cerrado_por,
        cerrado_en=e.cerrado_en.isoformat() if e.cerrado_en else None,
        creado_por=e.creado_por,
        tolerancia_dias=d.tolerancia_dias,
        puede_operar=d.puede_operar,
        renglones=[
            RenglonOut(
                id=f.renglon.id,
                fecha=f.renglon.fecha,
                concepto=f.renglon.concepto,
                comprobante=f.renglon.comprobante,
                importe=f.renglon.importe,
                grupo_id=f.grupo.id if f.grupo else None,
                automatico=f.grupo.automatico if f.grupo else False,
                conciliado_por=f.grupo.conciliado_por if f.grupo else None,
                movimientos=[_movimiento(m, conciliado=True) for m in f.movimientos],
                renglones_del_grupo=f.renglones_del_grupo,
                candidatos=[_movimiento(m) for m in f.candidatos],
                tipo_sugerido=(
                    (
                        Tipo.RECAUDACION.value
                        if f.renglon.importe > 0
                        else Tipo.COMISION_RECAUDACION.value
                    )
                    if f.canal
                    else _sugerido(f.renglon.concepto, f.renglon.importe, d.cuit_municipio)
                ),
                transferencia_propia=transferencia_propia(f.renglon.concepto, d.cuit_municipio),
                canal_id=f.canal.canal.id if f.canal else None,  # type: ignore[arg-type]
                canal=f.canal.canal.nombre if f.canal else None,
                canal_del_grupo=f.canal_del_grupo,
                diferencia_del_grupo=(f.grupo.diferencia if f.grupo else None),
                es_comision=bool(f.grupo and f.grupo.es_comision),
                en_un_cobro=bool(f.grupo and f.grupo.cobro_id),
                parecido=_movimiento(f.parecido) if f.parecido else None,
                diferencia_parecido=f.diferencia_parecido,
                dia=_dia(f.dia),
                comision=_comision_lote(f.comision),
                primero_del_dia=f.primero_del_dia,
            )
            for f in d.renglones
        ],
        pendientes=[_movimiento(m) for m in d.pendientes],
        resumen=ResumenOut(
            saldo_libro=r.saldo_libro,
            ingresos_pendientes=r.ingresos_pendientes,
            egresos_pendientes=r.egresos_pendientes,
            saldo_ajustado=r.saldo_ajustado,
            saldo_extracto=r.saldo_extracto,
            diferencia=r.diferencia,
            renglones_extracto=r.renglones_extracto,
            extracto_cuadra=r.extracto_cuadra,
            concilia=r.concilia,
            diferencias_canal=r.diferencias_canal,
        ),
        tolerancia_importe=d.tolerancia_importe,
        libro_importado=d.libro_importado,
        pistas_libro=[
            PistaLibroOut(
                movimiento_id=id_m,
                parecido_renglon_id=p.parecido.id if p.parecido else None,
                parecido_fecha=p.parecido.fecha if p.parecido else None,
                parecido_concepto=p.parecido.concepto if p.parecido else "",
                parecido_importe=p.parecido.importe if p.parecido else None,
                diferencia_parecido=p.diferencia_parecido,
                dia=_dia(p.dia),
            )
            for id_m, p in d.pistas_libro.items()
        ],
        canal_libro=d.canal_libro,
        conciliados_despues=[_movimiento(m, conciliado=True) for m in d.conciliados_despues],
        abiertos_antes=_periodos(d.abiertos_antes),
        huecos_antes=[HuecoOut(desde=x, hasta=y) for x, y in d.huecos_antes],
        puede_corregir_libro=d.puede_corregir_libro,
        saldo_inicial_libro=d.libro.saldo_inicial,
        liquidaciones=[
            LiquidacionCanalOut(
                canal_id=x.canal_id,
                mensaje_id=x.mensaje_id,
                asunto=x.asunto,
                recibido_en=x.recibido_en,
                adjuntos=[AdjuntoLiquidacionOut(id=a, nombre=n, tipo=t) for a, n, t in x.adjuntos],
                texto=x.texto,
            )
            for x in d.liquidaciones
        ],
        casi_iguales=[
            CasiIgualOut(
                renglon_id=c.renglon.id,
                fecha=c.renglon.fecha,
                concepto_banco=c.renglon.concepto,
                importe_banco=c.renglon.importe,
                movimiento_id=c.movimiento.id,
                concepto_libro=c.movimiento.concepto,
                importe_libro=c.renglon.importe - c.diferencia,
                diferencia=c.diferencia,
            )
            for c in d.casi_iguales
        ],
        canales_mes=[
            CanalDelMesOut(
                canal_id=c.canal_id,
                nombre=c.nombre,
                renglones=len(c.renglones),
                total_banco=c.total_banco,
                movimientos=len(c.movimientos),
                total_libro=c.total_libro,
                diferencia=c.diferencia,
                diferencia_anterior=c.diferencia_anterior,
            )
            for c in d.canales_mes
        ],
    )


@router.get("/conciliaciones/{id_extracto}", response_model=DetalleOut)
async def detalle(id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> DetalleOut:
    return await _detalle(session, alcance, id_extracto)


class SaldosIn(BaseModel):
    saldo_inicial: str = Field(max_length=40)
    saldo_final: str = Field(max_length=40)


@router.put("/conciliaciones/{id_extracto}/saldos", response_model=DetalleOut)
async def saldos(
    id_extracto: uuid.UUID, cuerpo: SaldosIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await conciliacion.actualizar_saldos(session, alcance, id_extracto, **cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


class SaldoLibroIn(BaseModel):
    saldo_visto: str = Field(max_length=40)
    saldo_correcto: str = Field(max_length=40)
    motivo: str = Field(max_length=1000)


@router.put("/conciliaciones/{id_extracto}/saldo-libro", response_model=DetalleOut)
async def saldo_libro(
    id_extracto: uuid.UUID, cuerpo: SaldoLibroIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await conciliacion.corregir_saldo_libro(
            session, alcance, id_extracto, **cuerpo.model_dump()
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


class RenglonIn(BaseModel):
    fecha: date
    concepto: str = Field(max_length=400)
    comprobante: str = Field(default="", max_length=80)
    importe: str = Field(max_length=40)


@router.post("/conciliaciones/{id_extracto}/renglones", response_model=DetalleOut)
async def agregar_renglon(
    id_extracto: uuid.UUID, cuerpo: RenglonIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await conciliacion.agregar_renglon(session, alcance, id_extracto, **cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


class ImportarIn(BaseModel):
    """Lo pegado o el archivo como texto (CSV), una planilla de Excel (.xlsx o .xls, en el campo
    `xlsx`) o el resumen en PDF del banco, en base64."""

    texto: str = Field(default="", max_length=1_000_000)
    xlsx: str = Field(default="", max_length=1_400_000)
    pdf: str = Field(default="", max_length=14_000_000)  # hasta 10 MB


class ImportadoOut(BaseModel):
    cantidad: int


@router.post("/conciliaciones/{id_extracto}/importar", response_model=ImportadoOut)
async def importar(
    id_extracto: uuid.UUID, cuerpo: ImportarIn, alcance: AlcanceDep, session: SessionDep
) -> ImportadoOut:
    try:
        n = await conciliacion.importar_renglones(
            session, alcance, id_extracto, texto=cuerpo.texto, xlsx=cuerpo.xlsx, pdf=cuerpo.pdf
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return ImportadoOut(cantidad=n)


@router.delete("/conciliaciones/{id_extracto}/renglones/{id_renglon}", response_model=DetalleOut)
async def quitar_renglon(
    id_extracto: uuid.UUID, id_renglon: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await conciliacion.quitar_renglon(session, alcance, id_extracto, id_renglon)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


class AutomaticoOut(BaseModel):
    pares: int  # total de renglones conciliados
    comisiones: int = 0  # de ellos, comisiones e IVA registradas en el libro
    casi_iguales: int = 0  # de ellos, parejas casi iguales con su ajuste
    comisiones_del_mes: int = 0  # de ellos, comisiones conciliadas por total, sin tocar el libro
    con_comision: int = 0  # de ellos, cobros conciliados por el porcentaje de la empresa
    anulaciones: int = 0  # aparte: movimientos del libro conciliados con su anulación


@router.post("/conciliaciones/{id_extracto}/automatico", response_model=AutomaticoOut)
async def automatico(
    id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> AutomaticoOut:
    try:
        a = await conciliacion.conciliar_automatico(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return AutomaticoOut(
        pares=a.total,
        comisiones=a.comisiones,
        casi_iguales=a.casi_iguales,
        comisiones_del_mes=a.comisiones_del_mes,
        con_comision=a.con_comision,
        anulaciones=a.anulaciones,
    )


class VincularIn(BaseModel):
    """Uno o varios movimientos del libro que suman lo que dice el renglón."""

    movimiento_id: uuid.UUID | None = None
    movimientos: list[uuid.UUID] = Field(default_factory=list, max_length=200)


@router.post(
    "/conciliaciones/{id_extracto}/renglones/{id_renglon}/vincular", response_model=DetalleOut
)
async def vincular(
    id_extracto: uuid.UUID,
    id_renglon: uuid.UUID,
    cuerpo: VincularIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> DetalleOut:
    ids = [*cuerpo.movimientos, *([cuerpo.movimiento_id] if cuerpo.movimiento_id else [])]
    try:
        await conciliacion.conciliar(
            session, alcance, id_extracto, renglones=[id_renglon], movimientos=ids
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


class GrupoIn(BaseModel):
    """Un renglón con varios movimientos, o varios renglones con un movimiento."""

    renglones: list[uuid.UUID] = Field(max_length=200)
    movimientos: list[uuid.UUID] = Field(max_length=200)


@router.post("/conciliaciones/{id_extracto}/grupos", response_model=DetalleOut)
async def conciliar_grupo(
    id_extracto: uuid.UUID, cuerpo: GrupoIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await conciliacion.conciliar(
            session,
            alcance,
            id_extracto,
            renglones=cuerpo.renglones,
            movimientos=cuerpo.movimientos,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


@router.post(
    "/conciliaciones/{id_extracto}/renglones/{id_renglon}/desvincular", response_model=DetalleOut
)
async def desvincular(
    id_extracto: uuid.UUID, id_renglon: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    try:
        await conciliacion.desvincular(session, alcance, id_extracto, id_renglon)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


class RegistrarRenglonIn(BaseModel):
    tipo: str = Field(max_length=40)
    concepto: str = Field(default="", max_length=400)
    canal: str = Field(default="", max_length=40)  # recaudación o comisión por canal
    bruto: str = Field(default="", max_length=40)  # recaudación: bruto de la liquidación
    ya_revisado: bool = False  # aunque el depósito parezca parte de un cobro del libro


@router.post(
    "/conciliaciones/{id_extracto}/renglones/{id_renglon}/registrar", response_model=DetalleOut
)
async def registrar_renglon(
    id_extracto: uuid.UUID,
    id_renglon: uuid.UUID,
    cuerpo: RegistrarRenglonIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> DetalleOut:
    try:
        if not cuerpo.ya_revisado:
            await armados.exigir_fuera_de_un_cobro(session, alcance, id_extracto, id_renglon)
        await conciliacion.registrar_desde_renglon(
            session,
            alcance,
            id_extracto,
            id_renglon,
            tipo=cuerpo.tipo,
            concepto=cuerpo.concepto,
            canal=cuerpo.canal,
            bruto=cuerpo.bruto,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


@router.post("/conciliaciones/{id_extracto}/cerrar", response_model=DetalleOut)
async def cerrar(id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> DetalleOut:
    try:
        await conciliacion.cerrar(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


# --- Vínculos contables y asientos propuestos --------------------------------------------------


class CuentaContableOut(BaseModel):
    """Cuenta patrimonial o partida. `id`: ``cuenta:<uuid>`` o ``partida:<código>``."""

    id: str
    grupo: str
    codigo: str
    nombre: str
    vigente: bool


class VinculoOut(BaseModel):
    clave: str
    grupo: str
    nombre: str
    cuenta: CuentaContableOut | None


class VinculosOut(BaseModel):
    filas: list[VinculoOut]
    cuentas: list[CuentaContableOut]
    puede_editar: bool


def _cuenta_contable(c: object | None) -> CuentaContableOut | None:
    if c is None:
        return None
    return CuentaContableOut.model_validate(c, from_attributes=True)


@router.get("/vinculos-contables", response_model=VinculosOut)
async def vinculos(alcance: AlcanceDep, session: SessionDep) -> VinculosOut:
    try:
        v = await contable.vinculos(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    return VinculosOut(
        filas=[
            VinculoOut(
                clave=f.clave, grupo=f.grupo, nombre=f.nombre, cuenta=_cuenta_contable(f.cuenta)
            )
            for f in v.filas
        ],
        cuentas=[CuentaContableOut.model_validate(c, from_attributes=True) for c in v.cuentas],
        puede_editar=v.puede_editar,
    )


class VinculoIn(BaseModel):
    clave: str = Field(max_length=80)
    cuenta_id: str | None = Field(default=None, max_length=60, pattern=r"^(cuenta|partida):\S+$")


class VinculosIn(BaseModel):
    vinculos: list[VinculoIn] = Field(max_length=500)


class VinculosGuardadosOut(BaseModel):
    cambiados: int


@router.put("/vinculos-contables", response_model=VinculosGuardadosOut)
async def fijar_vinculos(
    cuerpo: VinculosIn, alcance: AlcanceDep, session: SessionDep
) -> VinculosGuardadosOut:
    try:
        n = await contable.fijar_vinculos(
            session, alcance, {v.clave: v.cuenta_id for v in cuerpo.vinculos}
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return VinculosGuardadosOut(cambiados=n)


class LineaAsientoOut(BaseModel):
    que: str
    cuenta: str | None  # «1.1.1.02 Banco San Juan cta. cte.»; None si falta el vínculo
    debe: Decimal
    haber: Decimal


class AsientoOut(BaseModel):
    movimiento_id: uuid.UUID
    fecha: date
    concepto: str
    tipo: str
    conciliado: bool
    completo: bool
    balanceado: bool
    debe: Decimal
    haber: Decimal
    lineas: list[LineaAsientoOut]
    aviso: str = ""  # lo que falta además de las cuentas (por ejemplo, el bruto)
    en_diario: str | None = None  # «15/2026» si Contaduría ya lo pasó al libro diario


class AsientosOut(BaseModel):
    asientos: list[AsientoOut]
    sin_asiento: list[str]  # transferencias recibidas: su asiento sale de la cuenta que mandó
    faltan: list[str]


@router.get("/conciliaciones/{id_extracto}/asientos", response_model=AsientosOut)
async def asientos(id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> AsientosOut:
    try:
        a = await contable.asientos(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    ya = await diario.en_diario(session, [x.movimiento.id for x in a.asientos])
    return AsientosOut(
        asientos=[
            AsientoOut(
                movimiento_id=x.movimiento.id,
                fecha=x.movimiento.fecha,
                concepto=x.movimiento.concepto,
                tipo=ETIQUETA_TIPO[Tipo(x.movimiento.tipo)],
                conciliado=x.movimiento.grupo_id is not None,
                completo=x.asiento.completo,
                balanceado=x.asiento.balanceado,
                debe=x.asiento.debe,
                haber=x.asiento.haber,
                lineas=[
                    LineaAsientoOut(
                        que=li.que,
                        cuenta=f"{li.cuenta.codigo} {li.cuenta.nombre}" if li.cuenta else None,
                        debe=li.debe,
                        haber=li.haber,
                    )
                    for li in x.asiento.lineas
                ],
                aviso=x.asiento.aviso,
                en_diario=(f"{d.numero}/{d.ejercicio}" if (d := ya.get(x.movimiento.id)) else None),
            )
            for x in a.asientos
        ],
        sin_asiento=[servicio.describir(m) for m in a.sin_asiento],
        faltan=a.faltan,
    )


# --- Recaudación por canal ---------------------------------------------------------------------


class CanalOut(BaseModel):
    id: uuid.UUID
    nombre: str
    frases_credito: str
    frases_comision: str
    frases_libro: str
    acredita: str
    acredita_etiqueta: str
    porcentaje: Decimal | None  # lo que descuenta la empresa, con IVA
    tasas_comision: str  # de la comisión debitada aparte, sin IVA
    activo: bool
    actualizado_por: str
    actualizado_en: str


class CanalesOut(BaseModel):
    canales: list[CanalOut]
    puede_editar: bool
    acredita: list[OpcionCanalOut]


class OpcionCanalOut(BaseModel):
    valor: str
    etiqueta: str


class CanalIn(BaseModel):
    nombre: str = Field(max_length=200)
    frases_credito: str = Field(max_length=1000)
    frases_comision: str = Field(default="", max_length=1000)
    frases_libro: str | None = Field(default=None, max_length=1000)  # None: no se cambia
    acredita: str = Field(max_length=20)
    porcentaje: str | None = Field(default=None, max_length=20)  # None: no se cambia
    tasas_comision: str | None = Field(default=None, max_length=60)  # None: no se cambia
    activo: bool = True


def _canal(c: CanalModel) -> CanalOut:
    modo = Acredita(c.acredita)
    return CanalOut(
        id=c.id,
        nombre=c.nombre,
        frases_credito=c.frases_credito,
        frases_comision=c.frases_comision,
        frases_libro=c.frases_libro,
        acredita=modo.value,
        acredita_etiqueta=ETIQUETA_ACREDITA[modo],
        porcentaje=c.porcentaje,
        tasas_comision=c.tasas_comision,
        activo=c.activo,
        actualizado_por=c.actualizado_por,
        actualizado_en=c.actualizado_en.isoformat(),
    )


@router.get("/canales", response_model=CanalesOut)
async def listar_canales(alcance: AlcanceDep, session: SessionDep) -> CanalesOut:
    try:
        r = await canales.listar(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CanalesOut(
        canales=[_canal(c) for c in r.canales],
        puede_editar=r.puede_editar,
        acredita=[OpcionCanalOut(valor=a.value, etiqueta=ETIQUETA_ACREDITA[a]) for a in Acredita],
    )


async def _guardar_canal(
    session: AsyncSession, alcance: Alcance, id_canal: uuid.UUID | None, cuerpo: CanalIn
) -> CanalOut:
    try:
        c = await canales.guardar(
            session,
            alcance,
            id_canal,
            nombre=cuerpo.nombre,
            frases_credito=cuerpo.frases_credito,
            frases_comision=cuerpo.frases_comision,
            frases_libro=cuerpo.frases_libro,
            acredita=cuerpo.acredita,
            porcentaje=cuerpo.porcentaje,
            tasas_comision=cuerpo.tasas_comision,
            activo=cuerpo.activo,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _canal(c)


@router.post("/canales", response_model=CanalOut, status_code=201)
async def crear_canal(cuerpo: CanalIn, alcance: AlcanceDep, session: SessionDep) -> CanalOut:
    return await _guardar_canal(session, alcance, None, cuerpo)


@router.put("/canales/{id_canal}", response_model=CanalOut)
async def cambiar_canal(
    id_canal: uuid.UUID, cuerpo: CanalIn, alcance: AlcanceDep, session: SessionDep
) -> CanalOut:
    return await _guardar_canal(session, alcance, id_canal, cuerpo)


class RecaudacionOut(BaseModel):
    recaudaciones: int
    comisiones: int


@router.post("/conciliaciones/{id_extracto}/recaudacion", response_model=RecaudacionOut)
async def registrar_recaudacion(
    id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> RecaudacionOut:
    try:
        n, c = await conciliacion.registrar_recaudacion(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return RecaudacionOut(recaudaciones=n, comisiones=c)


@router.post("/conciliaciones/{id_extracto}/comisiones", response_model=RecaudacionOut)
async def registrar_comisiones(
    id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> RecaudacionOut:
    """Solo las comisiones (y su IVA) de los canales: no toca los créditos."""
    try:
        n, c = await conciliacion.registrar_recaudacion(
            session, alcance, id_extracto, solo_comisiones=True
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return RecaudacionOut(recaudaciones=n, comisiones=c)


class CantidadOut(BaseModel):
    conciliados: int


@router.post("/conciliaciones/{id_extracto}/casi-iguales", response_model=CantidadOut)
async def conciliar_casi_iguales(
    id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> CantidadOut:
    """Las parejas casi iguales que propone el sistema, cada una con su ajuste."""
    try:
        n = await conciliacion.conciliar_casi_iguales(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CantidadOut(conciliados=n)


class AjusteIn(BaseModel):
    renglon: uuid.UUID
    movimiento: uuid.UUID


@router.post("/conciliaciones/{id_extracto}/con-ajuste", response_model=DetalleOut)
async def conciliar_con_ajuste(
    id_extracto: uuid.UUID, cuerpo: AjusteIn, alcance: AlcanceDep, session: SessionDep
) -> DetalleOut:
    """Un renglón con el movimiento de importe parecido, con un ajuste por la diferencia."""
    try:
        await conciliacion.conciliar_con_ajuste(
            session, alcance, id_extracto, cuerpo.renglon, cuerpo.movimiento
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _detalle(session, alcance, id_extracto)


class ElegidosIn(BaseModel):
    renglones: list[uuid.UUID] = Field(max_length=500)
    movimientos: list[uuid.UUID] = Field(max_length=500)
    es_comision: bool = False  # la diferencia es la comisión de la empresa
    nota: str = Field(default="", max_length=400)


@router.post(
    "/conciliaciones/{id_extracto}/canales/{id_canal}/elegidos", response_model=CanalDelMesOut
)
async def conciliar_canal_elegidos(
    id_extracto: uuid.UUID,
    id_canal: uuid.UUID,
    cuerpo: ElegidosIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> CanalDelMesOut:
    """Los lotes del banco y los cobros del libro de un canal que se marcaron en «Ver el día»."""
    try:
        c = await conciliacion.conciliar_canal_elegidos(
            session,
            alcance,
            id_extracto,
            id_canal,
            cuerpo.renglones,
            cuerpo.movimientos,
            cuerpo.es_comision,
            cuerpo.nota,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CanalDelMesOut(
        canal_id=c.canal_id,
        nombre=c.nombre,
        renglones=len(c.renglones),
        total_banco=c.total_banco,
        movimientos=len(c.movimientos),
        total_libro=c.total_libro,
        diferencia=c.diferencia,
        diferencia_anterior=c.diferencia_anterior,
    )


@router.post("/conciliaciones/{id_extracto}/canales/{id_canal}", response_model=CanalDelMesOut)
async def conciliar_canal(
    id_extracto: uuid.UUID,
    id_canal: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    fecha: date | None = None,
) -> CanalDelMesOut:
    """Los cobros sueltos de un canal, por el total del mes o de un día (`?fecha=`)."""
    try:
        c = await conciliacion.conciliar_canal(session, alcance, id_extracto, id_canal, fecha)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CanalDelMesOut(
        canal_id=c.canal_id,
        nombre=c.nombre,
        renglones=len(c.renglones),
        total_banco=c.total_banco,
        movimientos=len(c.movimientos),
        total_libro=c.total_libro,
        diferencia=c.diferencia,
        diferencia_anterior=c.diferencia_anterior,
    )


class BrutoIn(BaseModel):
    bruto: str = Field(default="", max_length=40)  # vacío = borrar


@router.put("/movimientos/{id_movimiento}/bruto", response_model=MovimientoOut)
async def fijar_bruto(
    id_movimiento: uuid.UUID, cuerpo: BrutoIn, alcance: AlcanceDep, session: SessionDep
) -> MovimientoOut:
    try:
        m = await canales.fijar_bruto(session, alcance, id_movimiento, cuerpo.bruto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return _movimiento(m, conciliado=m.grupo_id is not None)


class FilaComisionOut(BaseModel):
    fecha: date
    banco: str
    concepto: str
    comprobante: str
    importe: Decimal
    como: str
    movimiento_id: uuid.UUID
    lote: ComisionLoteOut | None = None


class ComisionCanalOut(BaseModel):
    canal: str
    total: Decimal
    filas: list[FilaComisionOut]


class ControlCanalOut(BaseModel):
    canal: str
    porcentaje: Decimal | None
    cobrado: Decimal
    esperada: Decimal | None
    registrada: Decimal
    cargada: Decimal | None


class ComisionCargadaOut(BaseModel):
    fecha: date
    banco: str
    importe: Decimal
    canal: str


class ComisionesOut(BaseModel):
    desde: date
    hasta: date
    canales: list[ComisionCanalOut]
    total: Decimal
    sin_bruto: int
    sin_registrar: int
    control: list[ControlCanalOut]
    cargadas: list[ComisionCargadaOut]


async def _comisiones(
    session: AsyncSession, alcance: Alcance, anio: int, mes: int
) -> canales.Comisiones:
    try:
        return await canales.comisiones(session, alcance, anio, mes)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.get("/comisiones", response_model=ComisionesOut)
async def comisiones(
    alcance: AlcanceDep,
    session: SessionDep,
    anio: Annotated[int, Query(ge=2000, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> ComisionesOut:
    r = await _comisiones(session, alcance, anio, mes)
    return ComisionesOut(
        desde=r.desde,
        hasta=r.hasta,
        canales=[
            ComisionCanalOut(
                canal=c.canal,
                total=c.total,
                filas=[
                    FilaComisionOut(
                        fecha=f.fecha,
                        banco=f.banco,
                        concepto=f.concepto,
                        comprobante=f.comprobante,
                        importe=f.importe,
                        como=f.como,
                        movimiento_id=f.movimiento_id,
                        lote=_comision_lote(f.lote),
                    )
                    for f in c.filas
                ],
            )
            for c in r.canales
        ],
        total=r.total,
        sin_bruto=r.sin_bruto,
        sin_registrar=r.sin_registrar,
        control=[
            ControlCanalOut(
                canal=c.canal,
                porcentaje=c.porcentaje,
                cobrado=c.cobrado,
                esperada=c.esperada,
                registrada=c.registrada,
                cargada=c.cargada,
            )
            for c in r.control
        ],
        cargadas=[
            ComisionCargadaOut(fecha=x.fecha, banco=x.banco, importe=x.importe, canal=x.canal)
            for x in r.cargadas
        ],
    )


def _celda(valor: str) -> str:
    # Punto y coma como separador (Excel en castellano); comillas si hace falta. Un texto que
    # empieza con = + - @ se antepone con un apóstrofo para que Excel no lo tome como fórmula.
    if valor[:1] in ("=", "+", "-", "@"):
        valor = "'" + valor
    if any(c in valor for c in ';"\n'):
        valor = '"' + valor.replace('"', '""') + '"'
    return valor


@router.get("/comisiones.csv")
async def comisiones_csv(
    alcance: AlcanceDep,
    session: SessionDep,
    anio: Annotated[int, Query(ge=2000, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> Response:
    """El listado de comisiones del mes, para abrir en Excel (importes con coma decimal)."""
    r = await _comisiones(session, alcance, anio, mes)
    filas = [
        [
            "Canal",
            "Fecha",
            "Cuenta bancaria",
            "Concepto del banco",
            "Comprobante",
            "Cómo",
            "Importe",
            "Depósito",
            "Porcentaje",
            "Comisión según el porcentaje",
        ]
    ]
    for c in r.canales:
        for f in c.filas:
            filas.append(
                [
                    c.canal,
                    f.fecha.strftime("%d/%m/%Y"),
                    f.banco,
                    f.concepto,
                    f.comprobante,
                    f.como,
                    f"{f.importe:.2f}".replace(".", ","),
                    *(
                        [
                            f"{f.lote.total_lotes:.2f}".replace(".", ","),
                            f"{f.lote.tasa.normalize():f}".replace(".", ","),
                            f"{f.lote.esperada:.2f}".replace(".", ","),
                        ]
                        if f.lote and f.lote.tasa is not None
                        else ["", "", ""]
                    ),
                ]
            )
        filas.append([f"Total {c.canal}", "", "", "", "", "", f"{c.total:.2f}".replace(".", ",")])
    filas.append(["Total del mes", "", "", "", "", "", f"{r.total:.2f}".replace(".", ",")])
    texto = "\r\n".join(";".join(_celda(x) for x in fila) for fila in filas) + "\r\n"
    return Response(
        content=("\ufeff" + texto).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="comisiones-{anio}-{mes:02d}.csv"'},
    )


# --- Tarjetas: cobros del día, liquidaciones y cuenta puente ----------------------------------


class OpcionTarjetaOut(BaseModel):
    valor: str
    etiqueta: str


class CobroTarjetaOut(BaseModel):
    id: uuid.UUID
    fecha: date
    clase: str
    clase_etiqueta: str
    ramo: str
    ramo_etiqueta: str
    tarjeta: str
    importe: Decimal
    detalle: str
    de_caja: bool = False  # nace de un recibo de la caja: se anula desde la caja
    anulado: bool
    motivo_anulacion: str
    lineas: list[LineaAsientoOut]
    en_diario: str | None


class LiquidacionTarjetaOut(BaseModel):
    id: uuid.UUID
    numero: str
    tarjeta: str
    clase: str
    clase_etiqueta: str
    fecha_operacion: date
    fecha_pago: date
    cuenta_id: uuid.UUID
    banco: str
    bruto: Decimal
    arancel: Decimal
    iva: Decimal
    otros: Decimal
    neto: Decimal
    anulado: bool
    motivo_anulacion: str
    acreditacion: str | None  # «27/11/2026 CR TC MASTER… $ 1.234,56»
    acreditacion_id: uuid.UUID | None
    aviso: str


class AcreditableOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    fecha: date
    descripcion: str
    importe: Decimal
    vinculado: Decimal


class FilaPuenteOut(BaseModel):
    fecha: date
    clase: str
    clase_etiqueta: str
    cobrado: Decimal
    liquidado: Decimal
    diferencia: Decimal


class PendientePuenteOut(BaseModel):
    clase: str
    clase_etiqueta: str
    anterior: Decimal
    al_cierre: Decimal


class CuentaTarjetaOut(BaseModel):
    id: uuid.UUID
    nombre: str


class TarjetasOut(BaseModel):
    desde: date
    hasta: date
    cobros: list[CobroTarjetaOut]
    liquidaciones: list[LiquidacionTarjetaOut]
    sin_acreditar: list[LiquidacionTarjetaOut]
    acreditables: list[AcreditableOut]
    puente: list[FilaPuenteOut]
    pendiente: list[PendientePuenteOut]
    cuentas: list[CuentaTarjetaOut]
    clases: list[OpcionTarjetaOut]
    ramos: list[OpcionTarjetaOut]
    faltan: list[str]
    puede_operar: bool


def _lineas(asiento: Asiento) -> list[LineaAsientoOut]:
    return [
        LineaAsientoOut(
            que=li.que,
            cuenta=f"{li.cuenta.codigo} {li.cuenta.nombre}" if li.cuenta else None,
            debe=li.debe,
            haber=li.haber,
        )
        for li in asiento.lineas
    ]


def _cobro_tarjeta(x: tarjetas.CobroLeido) -> CobroTarjetaOut:
    c = x.cobro
    clase, ramo = ClaseTarjeta(c.clase), Ramo(c.ramo)
    return CobroTarjetaOut(
        id=c.id,
        fecha=c.fecha,
        clase=clase.value,
        clase_etiqueta=ETIQUETA_CLASE[clase],
        ramo=ramo.value,
        ramo_etiqueta=ETIQUETA_RAMO[ramo],
        tarjeta=c.tarjeta,
        importe=c.importe,
        detalle=c.detalle,
        de_caja=c.caja_cobro_id is not None,
        anulado=c.anulado,
        motivo_anulacion=c.motivo_anulacion,
        lineas=_lineas(x.asiento),
        en_diario=f"{x.en_diario.numero}/{x.en_diario.ejercicio}" if x.en_diario else None,
    )


def _liquidacion_tarjeta(x: tarjetas.LiquidacionLeida) -> LiquidacionTarjetaOut:
    q = x.liquidacion
    clase = ClaseTarjeta(q.clase)
    return LiquidacionTarjetaOut(
        id=q.id,
        numero=q.numero,
        tarjeta=q.tarjeta,
        clase=clase.value,
        clase_etiqueta=ETIQUETA_CLASE[clase],
        fecha_operacion=q.fecha_operacion,
        fecha_pago=q.fecha_pago,
        cuenta_id=q.cuenta_id,
        banco=x.banco,
        bruto=q.bruto,
        arancel=q.arancel,
        iva=q.iva,
        otros=q.otros,
        neto=q.neto,
        anulado=q.anulado,
        motivo_anulacion=q.motivo_anulacion,
        acreditacion=servicio.describir(x.acreditacion) if x.acreditacion else None,
        acreditacion_id=x.acreditacion.id if x.acreditacion else None,
        aviso=x.aviso,
    )


@router.get("/tarjetas", response_model=TarjetasOut)
async def ver_tarjetas(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> TarjetasOut:
    try:
        r = await tarjetas.tarjetas(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return TarjetasOut(
        desde=r.desde,
        hasta=r.hasta,
        cobros=[_cobro_tarjeta(x) for x in r.cobros],
        liquidaciones=[_liquidacion_tarjeta(x) for x in r.liquidaciones],
        sin_acreditar=[_liquidacion_tarjeta(x) for x in r.sin_acreditar],
        acreditables=[
            AcreditableOut(
                id=a.movimiento.id,
                cuenta_id=a.movimiento.cuenta_id,
                fecha=a.movimiento.fecha,
                descripcion=f"{a.banco} · {servicio.describir(a.movimiento)}",
                importe=a.movimiento.importe,
                vinculado=a.vinculado,
            )
            for a in r.acreditables
        ],
        puente=[
            FilaPuenteOut(
                fecha=f.fecha,
                clase=f.clase.value,
                clase_etiqueta=ETIQUETA_CLASE[f.clase],
                cobrado=f.cobrado,
                liquidado=f.liquidado,
                diferencia=f.diferencia,
            )
            for f in r.puente
        ],
        pendiente=[
            PendientePuenteOut(
                clase=c.value,
                clase_etiqueta=ETIQUETA_CLASE[c],
                anterior=r.pendiente_anterior[c],
                al_cierre=r.pendiente[c],
            )
            for c in ClaseTarjeta
        ],
        cuentas=[CuentaTarjetaOut(id=c.id, nombre=_nombre(c)) for c in r.cuentas],
        clases=[OpcionTarjetaOut(valor=c.value, etiqueta=ETIQUETA_CLASE[c]) for c in ClaseTarjeta],
        ramos=[OpcionTarjetaOut(valor=x.value, etiqueta=ETIQUETA_RAMO[x]) for x in Ramo],
        faltan=r.faltan,
        puede_operar=r.puede_operar,
    )


class CobroTarjetaIn(BaseModel):
    fecha: date
    clase: str = Field(max_length=20)
    ramo: str = Field(max_length=20)
    tarjeta: str = Field(max_length=80)
    importe: str = Field(max_length=40)
    detalle: str = Field(default="", max_length=400)


class CreadoOut(BaseModel):
    id: uuid.UUID


@router.post("/tarjetas/cobros", response_model=CreadoOut, status_code=201)
async def registrar_cobro_tarjeta(
    cuerpo: CobroTarjetaIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        c = await tarjetas.registrar_cobro(
            session,
            alcance,
            fecha=cuerpo.fecha,
            clase=cuerpo.clase,
            ramo=cuerpo.ramo,
            tarjeta=cuerpo.tarjeta,
            importe=cuerpo.importe,
            detalle=cuerpo.detalle,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=c.id)


@router.post("/tarjetas/cobros/{id_cobro}/anular", response_model=CreadoOut)
async def anular_cobro_tarjeta(
    id_cobro: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        c = await tarjetas.anular_cobro(session, alcance, id_cobro, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=c.id)


class LiquidacionTarjetaIn(BaseModel):
    numero: str = Field(max_length=60)
    tarjeta: str = Field(max_length=80)
    clase: str = Field(max_length=20)
    fecha_operacion: date
    fecha_pago: date
    cuenta_id: str = Field(max_length=40)
    bruto: str = Field(max_length=40)
    arancel: str = Field(default="", max_length=40)
    iva: str = Field(default="", max_length=40)
    otros: str = Field(default="", max_length=40)
    neto: str = Field(max_length=40)


@router.post("/tarjetas/liquidaciones", response_model=CreadoOut, status_code=201)
async def registrar_liquidacion_tarjeta(
    cuerpo: LiquidacionTarjetaIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        x = await tarjetas.registrar_liquidacion(
            session,
            alcance,
            numero=cuerpo.numero,
            tarjeta=cuerpo.tarjeta,
            clase=cuerpo.clase,
            fecha_operacion=cuerpo.fecha_operacion,
            fecha_pago=cuerpo.fecha_pago,
            cuenta=cuerpo.cuenta_id,
            bruto=cuerpo.bruto,
            arancel=cuerpo.arancel,
            iva=cuerpo.iva,
            otros=cuerpo.otros,
            neto=cuerpo.neto,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=x.id)


class VinculoAcreditacionIn(BaseModel):
    movimiento_id: uuid.UUID | None = None  # None = desvincular


@router.put("/tarjetas/liquidaciones/{id_liquidacion}/acreditacion", response_model=CreadoOut)
async def vincular_liquidacion_tarjeta(
    id_liquidacion: uuid.UUID,
    cuerpo: VinculoAcreditacionIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> CreadoOut:
    try:
        x = await tarjetas.vincular(session, alcance, id_liquidacion, cuerpo.movimiento_id)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=x.id)


@router.post("/tarjetas/liquidaciones/{id_liquidacion}/anular", response_model=CreadoOut)
async def anular_liquidacion_tarjeta(
    id_liquidacion: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        x = await tarjetas.anular_liquidacion(
            session, alcance, id_liquidacion, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=x.id)


# --- Colectores ------------------------------------------------------------------------------


class ColectorOut(BaseModel):
    id: uuid.UUID
    numero: int
    nombre: str
    porcentaje: Decimal
    activo: bool


class ColectorIn(BaseModel):
    numero: int
    nombre: str = Field(max_length=200)
    porcentaje: str = Field(max_length=20)
    activo: bool = True


class RendicionOut(BaseModel):
    id: uuid.UUID
    fecha: date
    colector: str
    colector_id: uuid.UUID
    ramo: str
    ramo_etiqueta: str
    destino: str
    destino_etiqueta: str
    banco: str
    importe: Decimal
    porcentaje: Decimal
    comision: Decimal
    detalle: str
    anulado: bool
    motivo_anulacion: str
    lineas: list[LineaAsientoOut]
    en_diario: int | None
    conciliado: bool


class ComisionColectorOut(BaseModel):
    colector: str
    numero: int
    recaudado: Decimal
    comision: Decimal
    rendiciones: int


class ColectoresOut(BaseModel):
    desde: date
    hasta: date
    colectores: list[ColectorOut]
    rendiciones: list[RendicionOut]
    comisiones: list[ComisionColectorOut]
    total_recaudado: Decimal
    total_comision: Decimal
    cuentas: list[CuentaTarjetaOut]
    ramos: list[OpcionTarjetaOut]
    destinos: list[OpcionTarjetaOut]
    faltan: list[str]
    puede_operar: bool
    puede_editar: bool


def _colector(c: ColectorModel) -> ColectorOut:
    return ColectorOut(
        id=c.id, numero=c.numero, nombre=c.nombre, porcentaje=c.porcentaje, activo=c.activo
    )


@router.get("/colectores", response_model=ColectoresOut)
async def ver_colectores(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> ColectoresOut:
    try:
        r = await colectores.colectores(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return ColectoresOut(
        desde=r.desde,
        hasta=r.hasta,
        colectores=[_colector(c) for c in r.colectores],
        rendiciones=[
            RendicionOut(
                id=x.rendicion.id,
                fecha=x.rendicion.fecha,
                colector=colectores.nombre_colector(x.colector),
                colector_id=x.colector.id,
                ramo=x.rendicion.ramo,
                ramo_etiqueta=ETIQUETA_RAMO[Ramo(x.rendicion.ramo)],
                destino=x.rendicion.destino,
                destino_etiqueta=ETIQUETA_DESTINO[Destino(x.rendicion.destino)],
                banco=x.banco,
                importe=x.rendicion.importe,
                porcentaje=x.rendicion.porcentaje,
                comision=x.rendicion.comision,
                detalle=x.rendicion.detalle,
                anulado=x.rendicion.anulado,
                motivo_anulacion=x.rendicion.motivo_anulacion,
                lineas=_lineas(x.asiento),
                en_diario=x.en_diario,
                conciliado=x.conciliado,
            )
            for x in r.rendiciones
        ],
        comisiones=[
            ComisionColectorOut(
                colector=colectores.nombre_colector(c.colector),
                numero=c.colector.numero,
                recaudado=c.recaudado,
                comision=c.comision,
                rendiciones=c.rendiciones,
            )
            for c in r.comisiones
        ],
        total_recaudado=r.total_recaudado,
        total_comision=r.total_comision,
        cuentas=[CuentaTarjetaOut(id=c.id, nombre=_nombre(c)) for c in r.cuentas],
        ramos=[OpcionTarjetaOut(valor=x.value, etiqueta=ETIQUETA_RAMO[x]) for x in Ramo],
        destinos=[OpcionTarjetaOut(valor=d.value, etiqueta=ETIQUETA_DESTINO[d]) for d in Destino],
        faltan=r.faltan,
        puede_operar=r.puede_operar,
        puede_editar=r.puede_editar,
    )


async def _guardar_colector(
    session: AsyncSession, alcance: Alcance, id_colector: uuid.UUID | None, cuerpo: ColectorIn
) -> ColectorOut:
    try:
        c = await colectores.guardar(
            session,
            alcance,
            id_colector,
            numero=cuerpo.numero,
            nombre=cuerpo.nombre,
            porcentaje=cuerpo.porcentaje,
            activo=cuerpo.activo,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _colector(c)


@router.post("/colectores", response_model=ColectorOut, status_code=201)
async def crear_colector(
    cuerpo: ColectorIn, alcance: AlcanceDep, session: SessionDep
) -> ColectorOut:
    return await _guardar_colector(session, alcance, None, cuerpo)


@router.put("/colectores/{id_colector}", response_model=ColectorOut)
async def cambiar_colector(
    id_colector: uuid.UUID, cuerpo: ColectorIn, alcance: AlcanceDep, session: SessionDep
) -> ColectorOut:
    return await _guardar_colector(session, alcance, id_colector, cuerpo)


class RendicionIn(BaseModel):
    colector_id: str = Field(max_length=40)
    fecha: date
    ramo: str = Field(max_length=20)
    destino: str = Field(max_length=20)
    cuenta_id: str = Field(default="", max_length=40)
    importe: str = Field(max_length=40)
    detalle: str = Field(default="", max_length=600)


@router.post("/colectores/rendiciones", response_model=CreadoOut, status_code=201)
async def registrar_rendicion(
    cuerpo: RendicionIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        r = await colectores.registrar_rendicion(
            session,
            alcance,
            colector=cuerpo.colector_id,
            fecha=cuerpo.fecha,
            ramo=cuerpo.ramo,
            destino=cuerpo.destino,
            cuenta=cuerpo.cuenta_id or None,
            importe=cuerpo.importe,
            detalle=cuerpo.detalle,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=r.id)


@router.post("/colectores/rendiciones/{id_rendicion}/anular", response_model=CreadoOut)
async def anular_rendicion(
    id_rendicion: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        r = await colectores.anular_rendicion(session, alcance, id_rendicion, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=r.id)


# --- Parte de Tesorería: transferencias y QR --------------------------------------------------


class CreditoParteOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    fecha: date
    concepto: str
    tipo_etiqueta: str
    importe: Decimal
    cobrado: Decimal  # el bruto si el canal acredita el neto


class RamoParteOut(BaseModel):
    ramo: str
    etiqueta: str
    importe: Decimal


class ParteOut(BaseModel):
    id: uuid.UUID
    fecha: date
    cuenta_id: uuid.UUID
    cuenta: str
    medio: str
    medio_etiqueta: str
    detalle: str
    ramos: list[RamoParteOut]
    total: Decimal
    confirmado: Decimal
    diferencia: Decimal
    aviso: str
    creditos: list[CreditoParteOut]
    lineas: list[LineaAsientoOut]
    en_diario: int | None
    anulado: bool
    motivo_anulacion: str


class PartesOut(BaseModel):
    desde: date
    hasta: date
    partes: list[ParteOut]
    pendientes: list[ParteOut]
    candidatos: list[CreditoParteOut]
    cuentas: list[CuentaTarjetaOut]
    medios: list[OpcionTarjetaOut]
    ramos: list[OpcionTarjetaOut]
    faltan: list[str]
    puede_operar: bool


def _credito(m: MovimientoModel, canales: dict[uuid.UUID, CanalModel]) -> CreditoParteOut:
    return CreditoParteOut(
        id=m.id,
        cuenta_id=m.cuenta_id,
        fecha=m.fecha,
        concepto=m.concepto,
        tipo_etiqueta=ETIQUETA_TIPO[Tipo(m.tipo)],
        importe=m.importe,
        cobrado=parte.cobrado(m, canales),
    )


def _parte(x: parte.ParteLeido, canales: dict[uuid.UUID, CanalModel]) -> ParteOut:
    p = x.parte
    return ParteOut(
        id=p.id,
        fecha=p.fecha,
        cuenta_id=p.cuenta_id,
        cuenta=_nombre(x.cuenta) if x.cuenta else "",
        medio=p.medio,
        medio_etiqueta=ETIQUETA_MEDIO[Medio(p.medio)],
        detalle=p.detalle,
        ramos=[
            RamoParteOut(ramo=r.value, etiqueta=ETIQUETA_RAMO[r], importe=imp)
            for r, imp in x.ramos.items()
        ],
        total=x.total,
        confirmado=x.confirmado,
        diferencia=x.total - x.confirmado,
        aviso=x.asiento.aviso,
        creditos=[_credito(m, canales) for m in x.movimientos],
        lineas=_lineas(x.asiento),
        en_diario=x.en_diario,
        anulado=p.anulado,
        motivo_anulacion=p.motivo_anulacion,
    )


@router.get("/partes", response_model=PartesOut)
async def ver_partes(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> PartesOut:
    try:
        r = await parte.partes(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PartesOut(
        desde=r.desde,
        hasta=r.hasta,
        partes=[_parte(x, r.canales) for x in r.partes],
        pendientes=[_parte(x, r.canales) for x in r.pendientes],
        candidatos=[_credito(m, r.canales) for m in r.candidatos],
        cuentas=[CuentaTarjetaOut(id=c.id, nombre=_nombre(c)) for c in r.cuentas],
        medios=[OpcionTarjetaOut(valor=m.value, etiqueta=ETIQUETA_MEDIO[m]) for m in Medio],
        ramos=[OpcionTarjetaOut(valor=x.value, etiqueta=ETIQUETA_RAMO[x]) for x in Ramo],
        faltan=r.faltan,
        puede_operar=r.puede_operar,
    )


class RamosParteIn(BaseModel):
    inmuebles: str = Field(default="", max_length=40)
    comercio: str = Field(default="", max_length=40)
    varios: str = Field(default="", max_length=40)
    detalle: str = Field(default="", max_length=400)

    def ramos(self) -> dict[str, str | None]:
        return {"inmuebles": self.inmuebles, "comercio": self.comercio, "varios": self.varios}


class ParteIn(RamosParteIn):
    fecha: date
    cuenta_id: str = Field(max_length=40)
    medio: str = Field(max_length=20)


@router.post("/partes", response_model=CreadoOut, status_code=201)
async def registrar_parte(cuerpo: ParteIn, alcance: AlcanceDep, session: SessionDep) -> CreadoOut:
    try:
        p = await parte.registrar(
            session,
            alcance,
            fecha=cuerpo.fecha,
            cuenta=cuerpo.cuenta_id,
            medio=cuerpo.medio,
            ramos=cuerpo.ramos(),
            detalle=cuerpo.detalle,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=p.id)


@router.put("/partes/{id_parte}", response_model=CreadoOut)
async def corregir_parte(
    id_parte: uuid.UUID, cuerpo: RamosParteIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        p = await parte.corregir(
            session, alcance, id_parte, ramos=cuerpo.ramos(), detalle=cuerpo.detalle
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=p.id)


class ConfirmadosIn(BaseModel):
    movimientos: list[uuid.UUID] = Field(max_length=1000)


@router.put("/partes/{id_parte}/confirmados", response_model=CreadoOut)
async def confirmar_parte(
    id_parte: uuid.UUID, cuerpo: ConfirmadosIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        p = await parte.confirmar(session, alcance, id_parte, cuerpo.movimientos)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=p.id)


@router.post("/partes/{id_parte}/anular", response_model=CreadoOut)
async def anular_parte(
    id_parte: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> CreadoOut:
    try:
        p = await parte.anular(session, alcance, id_parte, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return CreadoOut(id=p.id)
