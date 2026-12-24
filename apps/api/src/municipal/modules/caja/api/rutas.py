"""API de la caja de Tesorería: cajas y conceptos, apertura, cobros, depósitos y cierre.

Los permisos se controlan en `servicio`; acá solo se traducen sus errores. Los importes viajan como
texto decimal (nunca float).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.domain.tarjetas import ETIQUETA_CLASE, ClaseTarjeta
from municipal.modules.caja.application import servicio
from municipal.modules.caja.application.servicio import (
    LineaIn,
    NoExiste,
    Repetido,
    SinPermisoCaja,
    TarjetaIn,
    TransferenciaIn,
)
from municipal.modules.caja.domain.reglas import ETIQUETA_MEDIO, CajaInvalida, Medio, numero_recibo
from municipal.modules.caja.infrastructure.models import (
    CajaModel,
    CobroModel,
    ConceptoModel,
    LineaCobroModel,
    PosnetModel,
    SesionModel,
)
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _hoy
from municipal.modules.identidad.api.deps import ActorDep
from municipal.modules.rentas.domain.catalogo import GRUPOS, GRUPOS_ARANCEL
from municipal.modules.tesoreria.domain.reglas import formatear_cuit
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/caja", tags=["caja"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ERRORES = (NoExiste, SinPermisoCaja, CajaInvalida, Repetido)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoCaja):
        return HTTPException(403, str(exc))
    if isinstance(exc, Repetido):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


# --- Acceso y configuración --------------------------------------------------------------------


class AccesoOut(BaseModel):
    ve: bool
    opera: bool
    administra: bool
    hoy: date
    proximo_recibo: int


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await servicio.acceso(session, alcance)
    hoy = _hoy()
    return AccesoOut(
        ve=a.ve,
        opera=a.opera,
        administra=a.administra,
        hoy=hoy,
        proximo_recibo=await servicio.proximo_recibo(session, hoy.year),
    )


class ItemOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activo: bool


class ConceptoOut(ItemOut):
    codigo_boleta: str | None = None
    ramo: str | None = None
    importe_boleta: Decimal | None = None
    rubros: list[str] = []  # rubros de aranceles de Rentas que se cobran con este concepto


class ItemIn(BaseModel):
    nombre: str = Field(max_length=240)
    activo: bool = True


class ConceptoIn(ItemIn):
    codigo_boleta: str = Field(default="", max_length=10)
    ramo: str = Field(default="", max_length=20)
    importe_boleta: str = Field(default="", max_length=30)
    rubros: list[str] | None = Field(default=None, max_length=30)


def _caja(c: CajaModel) -> ItemOut:
    return ItemOut(id=c.id, nombre=c.nombre, activo=c.activa)


def _concepto(c: ConceptoModel, rubros: dict[uuid.UUID, list[str]]) -> ConceptoOut:
    return ConceptoOut(
        id=c.id,
        nombre=c.nombre,
        activo=c.activo,
        codigo_boleta=c.codigo_boleta,
        ramo=c.ramo,
        importe_boleta=c.importe_boleta,
        rubros=rubros.get(c.id, []),
    )


def _posnet(p: PosnetModel) -> ItemOut:
    return ItemOut(id=p.id, nombre=p.nombre, activo=p.activo)


async def _exigir_ve(session: AsyncSession, alcance: Alcance) -> None:
    if not (await servicio.acceso(session, alcance)).ve:
        raise HTTPException(403, "La caja la consultan Tesorería, Contaduría y Auditoría.")


@router.get("/configuracion/cajas", response_model=list[ItemOut])
async def lista_cajas(alcance: AlcanceDep, session: SessionDep) -> list[ItemOut]:
    await _exigir_ve(session, alcance)
    return [_caja(c) for c in await servicio.listar_cajas(session)]


@router.post("/configuracion/cajas", response_model=ItemOut, status_code=201)
async def crear_caja(cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep) -> ItemOut:
    try:
        c = await servicio.guardar_caja(
            session, alcance, None, nombre=cuerpo.nombre, activa=cuerpo.activo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _caja(c)


@router.put("/configuracion/cajas/{id_caja}", response_model=ItemOut)
async def editar_caja(
    id_caja: uuid.UUID, cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep
) -> ItemOut:
    try:
        c = await servicio.guardar_caja(
            session, alcance, id_caja, nombre=cuerpo.nombre, activa=cuerpo.activo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _caja(c)


@router.get("/configuracion/conceptos", response_model=list[ConceptoOut])
async def lista_conceptos(alcance: AlcanceDep, session: SessionDep) -> list[ConceptoOut]:
    await _exigir_ve(session, alcance)
    rubros = await servicio.rubros_por_concepto(session)
    return [_concepto(c, rubros) for c in await servicio.listar_conceptos(session)]


@router.get("/configuracion/rubros-rentas", response_model=dict[str, str])
async def rubros_de_rentas(alcance: AlcanceDep, session: SessionDep) -> dict[str, str]:
    """Los rubros de aranceles (código → nombre) para elegir con qué concepto se cobra cada uno."""
    await _exigir_ve(session, alcance)
    return {g: n for g, n in GRUPOS.items() if g in GRUPOS_ARANCEL}


async def _guardar_concepto(
    session: AsyncSession, alcance: Alcance, id_concepto: uuid.UUID | None, cuerpo: ConceptoIn
) -> ConceptoOut:
    try:
        c = await servicio.guardar_concepto(
            session,
            alcance,
            id_concepto,
            nombre=cuerpo.nombre,
            activo=cuerpo.activo,
            codigo_boleta=cuerpo.codigo_boleta,
            ramo=cuerpo.ramo,
            importe_boleta=cuerpo.importe_boleta,
            rubros=cuerpo.rubros,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _concepto(c, await servicio.rubros_por_concepto(session))


@router.post("/configuracion/conceptos", response_model=ConceptoOut, status_code=201)
async def crear_concepto(
    cuerpo: ConceptoIn, alcance: AlcanceDep, session: SessionDep
) -> ConceptoOut:
    return await _guardar_concepto(session, alcance, None, cuerpo)


@router.put("/configuracion/conceptos/{id_concepto}", response_model=ConceptoOut)
async def editar_concepto(
    id_concepto: uuid.UUID, cuerpo: ConceptoIn, alcance: AlcanceDep, session: SessionDep
) -> ConceptoOut:
    return await _guardar_concepto(session, alcance, id_concepto, cuerpo)


@router.get("/configuracion/posnets", response_model=list[ItemOut])
async def lista_posnets(alcance: AlcanceDep, session: SessionDep) -> list[ItemOut]:
    await _exigir_ve(session, alcance)
    return [_posnet(p) for p in await servicio.listar_posnets(session)]


@router.post("/configuracion/posnets", response_model=ItemOut, status_code=201)
async def crear_posnet(cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep) -> ItemOut:
    try:
        p = await servicio.guardar_posnet(
            session, alcance, None, nombre=cuerpo.nombre, activo=cuerpo.activo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _posnet(p)


@router.put("/configuracion/posnets/{id_posnet}", response_model=ItemOut)
async def editar_posnet(
    id_posnet: uuid.UUID, cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep
) -> ItemOut:
    try:
        p = await servicio.guardar_posnet(
            session, alcance, id_posnet, nombre=cuerpo.nombre, activo=cuerpo.activo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _posnet(p)


class BoletaIn(BaseModel):
    codigo: str = Field(max_length=120)


class BoletaOut(BaseModel):
    codigo: str
    numero: str
    tributo: str
    importe_1: Decimal
    vencimiento_1: date
    importe_2: Decimal | None
    vencimiento_2: date | None
    importe: Decimal  # lo que corresponde cobrar hoy
    vencimiento: date  # el vencimiento que aplica hoy
    detalle: str
    concepto_id: uuid.UUID | None
    concepto: str | None
    recibo_anterior: str | None


@router.post("/boletas/leer", response_model=BoletaOut)
async def leer_boleta(cuerpo: BoletaIn, alcance: AlcanceDep, session: SessionDep) -> BoletaOut:
    """Lee el código de barras de una boleta de Rentas. No guarda nada."""
    try:
        r = await servicio.leer_boleta(session, alcance, cuerpo.codigo)
    except ERRORES as exc:
        raise _error(exc) from exc
    b = r.boleta
    return BoletaOut(
        codigo=b.codigo,
        numero=b.numero,
        tributo=b.tributo,
        importe_1=b.importe_1,
        vencimiento_1=b.vencimiento_1,
        importe_2=b.importe_2,
        vencimiento_2=b.vencimiento_2,
        importe=r.importe,
        vencimiento=r.vencimiento,
        detalle=b.detalle(r.vencimiento),
        concepto_id=r.concepto.id if r.concepto else None,
        concepto=r.concepto.nombre if r.concepto else None,
        recibo_anterior=r.recibo_anterior,
    )


class NumeracionIn(BaseModel):
    anio: int
    proximo: int


@router.put("/configuracion/numeracion", response_model=AccesoOut)
async def numeracion(cuerpo: NumeracionIn, alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    try:
        await servicio.fijar_proximo_recibo(
            session, alcance, anio=cuerpo.anio, proximo=cuerpo.proximo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await acceso(alcance, session)


# --- Cajas y días ------------------------------------------------------------------------------


class SesionBreveOut(BaseModel):
    id: uuid.UUID
    caja_id: uuid.UUID
    caja: str
    fecha: date
    cerrada: bool
    fondo_inicial: Decimal
    efectivo_contado: Decimal | None
    diferencia: Decimal | None
    abierta_por: str
    cerrada_por: str | None


def _sesion_breve(s: SesionModel, c: CajaModel) -> SesionBreveOut:
    return SesionBreveOut(
        id=s.id,
        caja_id=c.id,
        caja=c.nombre,
        fecha=s.fecha,
        cerrada=s.cerrada,
        fondo_inicial=s.fondo_inicial,
        efectivo_contado=s.efectivo_contado,
        diferencia=s.diferencia,
        abierta_por=s.abierta_por,
        cerrada_por=s.cerrada_por,
    )


class EstadoCajaOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activa: bool
    abierta: SesionBreveOut | None
    ultima_cerrada: SesionBreveOut | None
    cheques_en_cartera: int


@router.get("/cajas", response_model=list[EstadoCajaOut])
async def cajas(alcance: AlcanceDep, session: SessionDep) -> list[EstadoCajaOut]:
    try:
        filas = await servicio.cajas(session, alcance)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        EstadoCajaOut(
            id=f.caja.id,
            nombre=f.caja.nombre,
            activa=f.caja.activa,
            abierta=_sesion_breve(f.abierta, f.caja) if f.abierta else None,
            ultima_cerrada=_sesion_breve(f.ultima_cerrada, f.caja) if f.ultima_cerrada else None,
            cheques_en_cartera=f.cheques_en_cartera,
        )
        for f in filas
    ]


class HistorialOut(SesionBreveOut):
    cobrado: Decimal
    cobros: int


@router.get("/dias", response_model=list[HistorialOut])
async def dias(
    alcance: AlcanceDep,
    session: SessionDep,
    caja: Annotated[uuid.UUID | None, Query()] = None,
) -> list[HistorialOut]:
    try:
        filas = await servicio.historial(session, alcance, id_caja=caja)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        HistorialOut(**_sesion_breve(s, c).model_dump(), cobrado=t, cobros=n)
        for s, c, t, n in filas
    ]


class AbrirIn(BaseModel):
    fondo_inicial: str = Field(max_length=40)
    motivo: str = Field(default="", max_length=2000)


@router.post("/cajas/{id_caja}/abrir", response_model=SesionBreveOut, status_code=201)
async def abrir(
    id_caja: uuid.UUID, cuerpo: AbrirIn, alcance: AlcanceDep, session: SessionDep
) -> SesionBreveOut:
    try:
        s = await servicio.abrir(
            session, alcance, id_caja, fondo_inicial=cuerpo.fondo_inicial, motivo=cuerpo.motivo
        )
        c = await session.get(CajaModel, s.caja_id)
    except ERRORES as exc:
        raise _error(exc) from exc
    assert c is not None
    return _sesion_breve(s, c)


# --- Un día de caja ----------------------------------------------------------------------------


class LineaOut(BaseModel):
    concepto_id: uuid.UUID
    concepto: str
    detalle: str
    importe: Decimal
    boleta: str = ""


class CobroOut(BaseModel):
    id: uuid.UUID
    recibo: str
    fecha: date
    contribuyente: str
    documento: str
    medio: str
    medio_etiqueta: str
    cheque_banco: str
    cheque_numero: str
    medio_detalle: str  # tarjeta (clase, marca, cupón, posnet) o transferencia (cuenta, n.º)
    importe: Decimal
    depositado: bool
    anulado: bool
    motivo_anulacion: str
    creado_por: str
    creado_en: datetime
    lineas: list[LineaOut]


def _documento(doc: str) -> str:
    return formatear_cuit(doc) if len(doc) == 11 else doc


def _detalle_medio(c: CobroModel, nombres: servicio.NombresMedios) -> str:
    if c.medio == Medio.TARJETA.value:
        partes = [f"{c.tarjeta_marca} {ETIQUETA_CLASE[ClaseTarjeta(c.tarjeta_clase)].lower()}"]
        if c.tarjeta_cupon:
            partes.append(f"cupón {c.tarjeta_cupon}")
        if c.posnet_id and c.posnet_id in nombres.posnets:
            partes.append(f"posnet {nombres.posnets[c.posnet_id]}")
        return " · ".join(partes)
    if c.medio == Medio.TRANSFERENCIA.value:
        cuenta = (
            nombres.cuentas.get(c.transferencia_cuenta_id) if c.transferencia_cuenta_id else None
        )
        partes = [f"a {cuenta or 'cuenta del municipio'}"]
        if c.transferencia_referencia:
            partes.append(f"operación {c.transferencia_referencia}")
        return " · ".join(partes)
    if c.medio == Medio.CHEQUE.value:
        return f"{c.cheque_banco} n.º {c.cheque_numero}"
    return ""


def _cobro(
    c: CobroModel, lineas: list[LineaCobroModel], nombres: servicio.NombresMedios
) -> CobroOut:
    return CobroOut(
        id=c.id,
        recibo=numero_recibo(c.anio, c.numero),
        fecha=c.fecha,
        contribuyente=c.contribuyente,
        documento=_documento(c.documento),
        medio=c.medio,
        medio_etiqueta=ETIQUETA_MEDIO[Medio(c.medio)],
        cheque_banco=c.cheque_banco,
        cheque_numero=c.cheque_numero,
        medio_detalle=_detalle_medio(c, nombres),
        importe=c.importe,
        depositado=c.deposito_id is not None,
        anulado=c.anulado,
        motivo_anulacion=c.motivo_anulacion,
        creado_por=c.creado_por,
        creado_en=c.creado_en,
        lineas=[
            LineaOut(
                concepto_id=x.concepto_id,
                concepto=x.concepto_nombre,
                detalle=x.detalle,
                importe=x.importe,
                boleta=x.boleta_numero,
            )
            for x in lineas
        ],
    )


class DepositoOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    cuenta: str
    fecha: date
    comprobante: str
    efectivo: Decimal
    cheques: Decimal
    importe: Decimal
    anulado: bool
    motivo_anulacion: str
    creado_por: str


class ArqueoOut(BaseModel):
    fondo_inicial: Decimal
    cobrado_efectivo: Decimal
    depositado_efectivo: Decimal
    esperado: Decimal
    contado: Decimal | None
    diferencia: Decimal | None


class ConceptoTotalOut(BaseModel):
    concepto: str
    importe: Decimal


class ChequeOut(BaseModel):
    cobro_id: uuid.UUID
    recibo: str
    fecha: date
    banco: str
    numero: str
    importe: Decimal


class JornadaOut(BaseModel):
    id: uuid.UUID
    caja_id: uuid.UUID
    caja: str
    fecha: date
    cerrada: bool
    abierta_por: str
    abierta_en: datetime
    motivo_fondo: str
    cerrada_por: str | None
    cerrada_en: datetime | None
    motivo_diferencia: str
    puede_operar: bool
    cobros: list[CobroOut]
    depositos: list[DepositoOut]
    arqueo: ArqueoOut
    cobrado_cheques: Decimal
    cobrado_tarjeta: Decimal
    cobrado_transferencia: Decimal
    cobrado_total: Decimal
    por_concepto: list[ConceptoTotalOut]
    cartera: list[ChequeOut]


async def _jornada(session: AsyncSession, alcance: Alcance, id_sesion: uuid.UUID) -> JornadaOut:
    try:
        j = await servicio.jornada(session, alcance, id_sesion)
    except ERRORES as exc:
        raise _error(exc) from exc
    s = j.sesion
    a = j.arqueo
    nombres = await servicio.nombres_medios(session)
    return JornadaOut(
        id=s.id,
        caja_id=j.caja.id,
        caja=j.caja.nombre,
        fecha=s.fecha,
        cerrada=s.cerrada,
        abierta_por=s.abierta_por,
        abierta_en=s.abierta_en,
        motivo_fondo=s.motivo_fondo,
        cerrada_por=s.cerrada_por,
        cerrada_en=s.cerrada_en,
        motivo_diferencia=s.motivo_diferencia,
        puede_operar=j.puede_operar,
        cobros=[_cobro(f.cobro, f.lineas, nombres) for f in j.cobros],
        depositos=[
            DepositoOut(
                id=f.deposito.id,
                cuenta_id=f.cuenta.id,
                cuenta=f"{f.cuenta.banco} n.º {f.cuenta.numero}",
                fecha=f.deposito.fecha,
                comprobante=f.deposito.comprobante,
                efectivo=f.deposito.efectivo,
                cheques=f.deposito.cheques,
                importe=f.deposito.importe,
                anulado=f.deposito.anulado,
                motivo_anulacion=f.deposito.motivo_anulacion,
                creado_por=f.deposito.creado_por,
            )
            for f in j.depositos
        ],
        arqueo=ArqueoOut(
            fondo_inicial=a.fondo_inicial,
            cobrado_efectivo=a.cobrado_efectivo,
            depositado_efectivo=a.depositado_efectivo,
            esperado=a.esperado,
            contado=a.contado,
            diferencia=a.diferencia,
        ),
        cobrado_cheques=j.cobrado_cheques,
        cobrado_tarjeta=j.cobrado_tarjeta,
        cobrado_transferencia=j.cobrado_transferencia,
        cobrado_total=a.cobrado_efectivo
        + j.cobrado_cheques
        + j.cobrado_tarjeta
        + j.cobrado_transferencia,
        por_concepto=[ConceptoTotalOut(concepto=n, importe=i) for n, i in j.por_concepto],
        cartera=[
            ChequeOut(
                cobro_id=c.id,
                recibo=numero_recibo(c.anio, c.numero),
                fecha=c.fecha,
                banco=c.cheque_banco,
                numero=c.cheque_numero,
                importe=c.importe,
            )
            for c in j.cartera
        ],
    )


@router.get("/dias/{id_sesion}", response_model=JornadaOut)
async def jornada(id_sesion: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> JornadaOut:
    return await _jornada(session, alcance, id_sesion)


class LiquidacionIn(BaseModel):
    numero: str = Field(max_length=40)


class RenglonLiquidacionOut(BaseModel):
    concepto_id: uuid.UUID
    concepto: str
    detalle: str
    importe: Decimal


class LiquidacionOut(BaseModel):
    id: uuid.UUID
    numero: str
    contribuyente: str
    documento: str
    objeto: str  # «Nomenclatura catastral …», «N.º de comercio …» o vacío
    vence_el: date
    importe: Decimal
    renglones: list[RenglonLiquidacionOut]


@router.post("/liquidaciones/leer", response_model=LiquidacionOut)
async def leer_liquidacion(
    cuerpo: LiquidacionIn, alcance: AlcanceDep, session: SessionDep
) -> LiquidacionOut:
    """Busca una liquidación de aranceles por su número. No guarda nada."""
    try:
        r = await servicio.leer_liquidacion(session, alcance, cuerpo.numero)
    except ERRORES as exc:
        raise _error(exc) from exc
    liq = r.datos.liquidacion
    return LiquidacionOut(
        id=liq.id,
        numero=r.datos.numero,
        contribuyente=liq.contribuyente,
        documento=liq.documento,
        objeto=r.datos.objeto,
        vence_el=liq.vence_el,
        importe=liq.importe,
        renglones=[
            RenglonLiquidacionOut(
                concepto_id=x.concepto.id,
                concepto=x.concepto.nombre,
                detalle=x.detalle,
                importe=x.importe,
            )
            for x in r.renglones
        ],
    )


class LineaCobroIn(BaseModel):
    concepto_id: uuid.UUID
    detalle: str = Field(default="", max_length=400)
    importe: str = Field(default="", max_length=40)
    codigo_barras: str = Field(default="", max_length=120)


class CobroIn(BaseModel):
    contribuyente: str = Field(default="", max_length=400)
    documento: str = Field(default="", max_length=40)
    medio: str = Field(max_length=20)
    cheque_banco: str = Field(default="", max_length=160)
    cheque_numero: str = Field(default="", max_length=60)
    tarjeta_clase: str = Field(default="", max_length=20)
    tarjeta_marca: str = Field(default="", max_length=80)
    tarjeta_cupon: str = Field(default="", max_length=60)
    posnet_id: uuid.UUID | None = None
    transferencia_cuenta_id: uuid.UUID | None = None
    transferencia_referencia: str = Field(default="", max_length=80)
    lineas: list[LineaCobroIn] = Field(max_length=100)
    liquidaciones: list[uuid.UUID] = Field(default_factory=list, max_length=30)


class CobradoOut(BaseModel):
    id: uuid.UUID
    recibo: str


@router.post("/dias/{id_sesion}/cobros", response_model=CobradoOut, status_code=201)
async def cobrar(
    id_sesion: uuid.UUID, cuerpo: CobroIn, alcance: AlcanceDep, session: SessionDep
) -> CobradoOut:
    try:
        c = await servicio.cobrar(
            session,
            alcance,
            id_sesion,
            contribuyente=cuerpo.contribuyente,
            documento=cuerpo.documento,
            medio=cuerpo.medio,
            cheque_banco=cuerpo.cheque_banco,
            cheque_numero=cuerpo.cheque_numero,
            lineas=[
                LineaIn(x.concepto_id, x.detalle, x.importe, x.codigo_barras) for x in cuerpo.lineas
            ],
            tarjeta=TarjetaIn(
                cuerpo.tarjeta_clase, cuerpo.tarjeta_marca, cuerpo.tarjeta_cupon, cuerpo.posnet_id
            ),
            transferencia=TransferenciaIn(
                cuerpo.transferencia_cuenta_id, cuerpo.transferencia_referencia
            ),
            ids_liquidaciones=cuerpo.liquidaciones,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return CobradoOut(id=c.id, recibo=numero_recibo(c.anio, c.numero))


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)


@router.post("/dias/{id_sesion}/cobros/{id_cobro}/anular", response_model=JornadaOut)
async def anular_cobro(
    id_sesion: uuid.UUID,
    id_cobro: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> JornadaOut:
    try:
        await servicio.anular_cobro(session, alcance, id_sesion, id_cobro, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _jornada(session, alcance, id_sesion)


class DepositoIn(BaseModel):
    cuenta_id: uuid.UUID
    comprobante: str = Field(max_length=80)
    efectivo: str = Field(default="0", max_length=40)
    cheques: list[uuid.UUID] = Field(default_factory=list, max_length=500)


@router.post("/dias/{id_sesion}/depositos", response_model=JornadaOut)
async def depositar(
    id_sesion: uuid.UUID, cuerpo: DepositoIn, alcance: AlcanceDep, session: SessionDep
) -> JornadaOut:
    try:
        await servicio.depositar(
            session,
            alcance,
            id_sesion,
            id_cuenta=cuerpo.cuenta_id,
            comprobante=cuerpo.comprobante,
            efectivo=cuerpo.efectivo,
            cheques=cuerpo.cheques,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _jornada(session, alcance, id_sesion)


@router.post("/dias/{id_sesion}/depositos/{id_deposito}/anular", response_model=JornadaOut)
async def anular_deposito(
    id_sesion: uuid.UUID,
    id_deposito: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> JornadaOut:
    try:
        await servicio.anular_deposito(
            session, alcance, id_sesion, id_deposito, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _jornada(session, alcance, id_sesion)


class CierreIn(BaseModel):
    efectivo_contado: str = Field(max_length=40)
    motivo: str = Field(default="", max_length=2000)


@router.post("/dias/{id_sesion}/cerrar", response_model=JornadaOut)
async def cerrar(
    id_sesion: uuid.UUID, cuerpo: CierreIn, alcance: AlcanceDep, session: SessionDep
) -> JornadaOut:
    try:
        await servicio.cerrar(
            session,
            alcance,
            id_sesion,
            efectivo_contado=cuerpo.efectivo_contado,
            motivo=cuerpo.motivo,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await _jornada(session, alcance, id_sesion)


class ReciboOut(CobroOut):
    caja: str


@router.get("/recibos/{id_cobro}", response_model=ReciboOut)
async def recibo(id_cobro: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> ReciboOut:
    try:
        r = await servicio.recibo(session, alcance, id_cobro)
    except ERRORES as exc:
        raise _error(exc) from exc
    nombres = await servicio.nombres_medios(session)
    return ReciboOut(**_cobro(r.cobro, r.lineas, nombres).model_dump(), caja=r.caja.nombre)
