"""Casos de uso de la orden de pago, la intervención concomitante y el pago (etapa 10).
Ver `domain/reglas.py`.

Quién hace qué, siempre con el expediente recibido en su oficina (igual que el resto del
circuito): Contaduría emite la orden de pago desde el compromiso, Auditoría hace la intervención
concomitante y Tesorería paga a cada beneficiario, practica las retenciones y agrega el recibo.
Cada paso agrega su actuación foliada al expediente y queda en `auditoria.evento`, en la misma
transacción. Una orden de pago sin pagos se anula con motivo; un pago sin recibo, también.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import extract, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro as libro_banco
from municipal.modules.bancos.domain.reglas import Origen, Tipo
from municipal.modules.compras.infrastructure.models import PedidoModel
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import (
    ExpedienteInvalido,
    SinPermisoExpediente,
    identificacion,
)
from municipal.modules.expedientes.infrastructure.models import ExpedienteModel
from municipal.modules.gasto.application import servicio as gasto
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.gasto.domain.recepcion import comprobante
from municipal.modules.gasto.domain.reglas import (
    ETIQUETA_RESULTADO,
    LARGO_TEXTO,
    MINIMO_MOTIVO,
    NUMERO_MAXIMO,
    GastoInvalido,
    ResultadoIntervencion,
    validar_motivo,
    validar_texto,
)
from municipal.modules.gasto.infrastructure.models import (
    CompromisoModel,
    DecretoModel,
    FacturaModel,
    IntervencionModel,
    LineaCompromisoModel,
    PreventivaModel,
)
from municipal.modules.identidad.domain.actor import Permiso
from municipal.modules.proveedores.infrastructure.models import ProveedorModel
from municipal.modules.tesoreria.domain.letras import pesos_en_letras
from municipal.modules.tesoreria.domain.reglas import (
    ETIQUETA_ETAPA,
    ETIQUETA_MEDIO,
    BaseCalculo,
    EstadoLinea,
    Etapa,
    Medio,
    TesoreriaInvalida,
    base_de,
    etapa_actual,
    exigir_neto,
    formatear_cuit,
    leer_importe_sin_iva,
    leer_medio,
    leer_monto,
    numero_certificado,
    pide_importe_sin_iva,
    validar_comprobante,
    validar_recibo,
)
from municipal.modules.tesoreria.domain.reglas_retencion import (
    Modo,
    Regla,
    Resultado,
    Tramo,
)
from municipal.modules.tesoreria.domain.reglas_retencion import (
    calcular as calcular_regla,
)
from municipal.modules.tesoreria.infrastructure.models import (
    ConceptoRetencionModel,
    CondicionRetencionModel,
    ConfiguracionModel,
    CuentaModel,
    ExclusionRetencionModel,
    LineaOrdenModel,
    NumeradorModel,
    OrdenPagoModel,
    PagoModel,
    ProveedorRetencionModel,
    ReglaRetencionModel,
    RetencionModel,
    TipoRetencionModel,
    TramoRetencionModel,
    VersionRetencionModel,
)
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha


class NoExiste(LookupError):
    pass


class SinPermisoTesoreria(PermissionError):
    pass


class Repetido(ValueError):
    pass


TIPOS_NUMERADOR = ("orden_pago", "certificado")


# --- Configuración y acceso --------------------------------------------------------------------


async def configuracion(session: AsyncSession) -> ConfiguracionModel:
    fila = await session.get(ConfiguracionModel, 1)
    if fila is None:  # la migración siembra la fila
        raise NoExiste("Falta la configuración de Tesorería.")
    return fila


@dataclass(frozen=True, slots=True)
class AccesoTesoreria:
    config: ConfiguracionModel
    oficina_contaduria: str
    oficina_auditoria: str
    es_contaduria: bool
    es_auditoria: bool
    es_tesoreria: bool
    configura: bool

    @property
    def administra(self) -> bool:
        """Carga retenciones, cuentas y datos del agente: Tesorería o un administrador."""
        return self.es_tesoreria or self.configura

    @property
    def ve_retenciones(self) -> bool:
        """Ve los parámetros de las retenciones, su historial, las practicadas y los
        certificados, sin cambiarlos: además de quien administra, Contaduría y Auditoría."""
        return self.administra or self.es_contaduria or self.es_auditoria


async def acceso(session: AsyncSession, alcance: Alcance) -> AccesoTesoreria:
    cfg = await configuracion(session)
    g = await gasto.configuracion(session)
    mias = alcance.oficinas
    return AccesoTesoreria(
        config=cfg,
        oficina_contaduria=g.oficina_contaduria,
        oficina_auditoria=g.oficina_auditoria,
        es_contaduria=g.oficina_contaduria in mias,
        es_auditoria=g.oficina_auditoria in mias,
        es_tesoreria=cfg.oficina_tesoreria in mias,
        configura=alcance.actor.puede(Permiso.CONFIGURAR),
    )


def _exigir_participa(alcance: Alcance) -> None:
    if not alcance.participa:
        raise SinPermisoTesoreria(expedientes.SIN_ACCESO)


# --- Numeración --------------------------------------------------------------------------------


async def siguiente_numero(session: AsyncSession, tipo: str, anio: int) -> int:
    await session.execute(
        pg_insert(NumeradorModel).values(tipo=tipo, anio=anio, ultimo=0).on_conflict_do_nothing()
    )
    fila = await session.get(
        NumeradorModel, (tipo, anio), with_for_update=True, populate_existing=True
    )
    assert fila is not None
    fila.ultimo += 1
    if fila.ultimo > NUMERO_MAXIMO:
        raise TesoreriaInvalida("Se agotó la numeración del año: revisá el próximo número.")
    return fila.ultimo


async def proximo_numero(session: AsyncSession, tipo: str, anio: int) -> int:
    fila = await session.get(NumeradorModel, (tipo, anio))
    return (fila.ultimo if fila else 0) + 1


# --- Lectura del circuito de un pedido ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaPago:
    linea: LineaOrdenModel
    factura: FacturaModel
    cuit: str
    pago: PagoModel | None
    retenciones: list[RetencionModel]
    calculo: Calculo | None  # para pagar hoy, solo si el usuario puede pagar


@dataclass(frozen=True, slots=True)
class AccionesPago:
    orden: bool = False
    anular_orden: bool = False
    intervencion: bool = False
    pagar: bool = False
    anular_pago: bool = False
    recibo: bool = False


@dataclass(frozen=True, slots=True)
class Circuito:
    etapa: Etapa | None  # None mientras no haya compromiso
    compromiso: CompromisoModel | None
    lineas_compromiso: list[LineaCompromisoModel]
    orden: OrdenPagoModel | None
    anuladas: list[OrdenPagoModel]
    intervenciones: list[IntervencionModel]
    filas: list[FilaPago]
    pagos_anulados: list[PagoModel]
    acciones: AccionesPago
    cuentas: list[CuentaModel] = field(default_factory=list)
    # Todos los de la compra: con entregas en partes hay uno por tanda facturada.
    compromisos: list[tuple[CompromisoModel, Etapa]] = field(default_factory=list)


async def _compromisos(session: AsyncSession, prev: PreventivaModel) -> list[CompromisoModel]:
    """Uno por cada tanda de facturas, en el orden en que se emitieron."""
    return list(
        (
            await session.execute(
                select(CompromisoModel)
                .where(CompromisoModel.preventiva_id == prev.id)
                .order_by(CompromisoModel.creado_en)
            )
        ).scalars()
    )


async def _lineas_compromiso(
    session: AsyncSession, comp: CompromisoModel
) -> list[LineaCompromisoModel]:
    return list(
        (
            await session.execute(
                select(LineaCompromisoModel)
                .where(LineaCompromisoModel.compromiso_id == comp.id)
                .order_by(LineaCompromisoModel.proveedor_nombre)
            )
        ).scalars()
    )


async def _etapa_de(session: AsyncSession, comp: CompromisoModel) -> Etapa:
    orden, _ = await _ordenes(session, comp)
    if orden is None:
        return Etapa.ORDEN
    pagos = {p.linea_id: p for p in await _pagos(session, orden) if not p.anulado}
    lineas = [x[0] for x in await _lineas(session, orden)]
    return _etapa(orden, await _intervenciones(session, orden), pagos, lineas)


async def etapas_de_compromisos(
    session: AsyncSession, prev: PreventivaModel
) -> list[tuple[CompromisoModel, Etapa]]:
    return [(c, await _etapa_de(session, c)) for c in await _compromisos(session, prev)]


async def _ordenes(
    session: AsyncSession, comp: CompromisoModel, para_actualizar: bool = False
) -> tuple[OrdenPagoModel | None, list[OrdenPagoModel]]:
    consulta = (
        select(OrdenPagoModel)
        .where(OrdenPagoModel.compromiso_id == comp.id)
        .order_by(OrdenPagoModel.creada_en)
    )
    if para_actualizar:
        consulta = consulta.with_for_update()
    todas = list((await session.execute(consulta)).scalars())
    vigente = next((o for o in todas if not o.anulada), None)
    return vigente, [o for o in todas if o.anulada]


async def _intervenciones(session: AsyncSession, orden: OrdenPagoModel) -> list[IntervencionModel]:
    return list(
        (
            await session.execute(
                select(IntervencionModel)
                .where(
                    IntervencionModel.orden_pago_id == orden.id,
                    IntervencionModel.caracter == "concomitante",
                )
                .order_by(IntervencionModel.creada_en)
            )
        ).scalars()
    )


async def _lineas(
    session: AsyncSession, orden: OrdenPagoModel
) -> list[tuple[LineaOrdenModel, FacturaModel, str]]:
    filas = (
        await session.execute(
            select(LineaOrdenModel, FacturaModel, ProveedorModel.cuit)
            .join(FacturaModel, FacturaModel.id == LineaOrdenModel.factura_id)
            .join(ProveedorModel, ProveedorModel.id == LineaOrdenModel.proveedor_id)
            .where(LineaOrdenModel.orden_pago_id == orden.id)
            .order_by(LineaOrdenModel.proveedor_nombre)
        )
    ).all()
    return [(linea, fac, cuit) for linea, fac, cuit in filas]


async def _pagos(session: AsyncSession, orden: OrdenPagoModel) -> list[PagoModel]:
    return list(
        (
            await session.execute(
                select(PagoModel)
                .where(PagoModel.orden_pago_id == orden.id)
                .order_by(PagoModel.creado_en)
            )
        ).scalars()
    )


async def _retenciones(session: AsyncSession, pagos: list[PagoModel]) -> list[RetencionModel]:
    if not pagos:
        return []
    return list(
        (
            await session.execute(
                select(RetencionModel)
                .where(RetencionModel.pago_id.in_([p.id for p in pagos]))
                .order_by(RetencionModel.tipo_nombre)
            )
        ).scalars()
    )


def _favorable(intervenciones: list[IntervencionModel]) -> bool:
    return bool(intervenciones) and intervenciones[-1].resultado != ResultadoIntervencion.OBSERVADA


def _etapa(
    orden: OrdenPagoModel | None,
    intervenciones: list[IntervencionModel],
    vigentes: dict[uuid.UUID, PagoModel],
    lineas: list[LineaOrdenModel],
) -> Etapa:
    return etapa_actual(
        hay_orden=orden is not None,
        intervencion_favorable=_favorable(intervenciones),
        lineas=[
            EstadoLinea(
                pagada=linea.id in vigentes,
                con_recibo=linea.id in vigentes and bool(vigentes[linea.id].recibo_numero),
            )
            for linea in lineas
        ],
    )


async def tipos_activos(session: AsyncSession) -> list[TipoRetencionModel]:
    return list(
        (
            await session.execute(
                select(TipoRetencionModel)
                .where(TipoRetencionModel.activa.is_(True))
                .order_by(TipoRetencionModel.nombre)
            )
        ).scalars()
    )


@dataclass(frozen=True, slots=True)
class Vigente:
    """Una retención activa con su versión vigente a una fecha y las reglas de esa versión."""

    tipo: TipoRetencionModel
    version: VersionRetencionModel
    reglas: dict[tuple[uuid.UUID, uuid.UUID], tuple[ReglaRetencionModel, Regla]]
    conceptos: list[ConceptoRetencionModel]  # activos y con alguna regla en la versión
    condiciones: list[CondicionRetencionModel]


async def versiones_vigentes(
    session: AsyncSession, fecha: date
) -> tuple[list[Vigente], list[TipoRetencionModel]]:
    """Las retenciones activas con su versión vigente en `fecha` (y sus reglas), y las que no
    tienen versión vigente o cuya versión todavía no tiene reglas: esas no se retienen."""
    tipos = await tipos_activos(session)
    versiones = {
        v.tipo_id: v
        for v in (
            await session.execute(
                select(VersionRetencionModel).where(
                    VersionRetencionModel.tipo_id.in_([t.id for t in tipos]),
                    VersionRetencionModel.desde <= fecha,
                    (VersionRetencionModel.hasta.is_(None))
                    | (VersionRetencionModel.hasta >= fecha),
                )
            )
        ).scalars()
    }
    reglas = await reglas_de_versiones(session, [v.id for v in versiones.values()])
    ids_tipos = list(versiones)
    conceptos = list(
        (
            await session.execute(
                select(ConceptoRetencionModel)
                .where(
                    ConceptoRetencionModel.tipo_id.in_(ids_tipos),
                    ConceptoRetencionModel.activo.is_(True),
                )
                .order_by(ConceptoRetencionModel.codigo, ConceptoRetencionModel.nombre)
            )
        ).scalars()
    )
    condiciones = list(
        (
            await session.execute(
                select(CondicionRetencionModel)
                .where(
                    CondicionRetencionModel.tipo_id.in_(ids_tipos),
                    CondicionRetencionModel.activo.is_(True),
                )
                .order_by(CondicionRetencionModel.nombre)
            )
        ).scalars()
    )
    con: list[Vigente] = []
    sin: list[TipoRetencionModel] = []
    for t in tipos:
        v = versiones.get(t.id)
        de_la_version = reglas.get(v.id, []) if v is not None else []
        if v is None or not de_la_version:
            sin.append(t)
            continue
        por_par = {(r.concepto_id, r.condicion_id): (r, regla) for r, regla in de_la_version}
        con_concepto = {c for c, _ in por_par}
        con_condicion = {c for _, c in por_par}
        con.append(
            Vigente(
                t,
                v,
                por_par,
                [c for c in conceptos if c.tipo_id == t.id and c.id in con_concepto],
                [c for c in condiciones if c.tipo_id == t.id and c.id in con_condicion],
            )
        )
    return con, sin


def regla_de(fila: ReglaRetencionModel, tramos: list[TramoRetencionModel]) -> Regla:
    return Regla(
        modo=Modo(fila.modo),
        base=BaseCalculo(fila.base),
        alicuota=fila.alicuota,
        tramos=[Tramo(t.desde, t.hasta, t.fijo, t.porcentaje) for t in tramos],
        minimo_no_sujeto=fila.minimo_no_sujeto,
        minimo_retencion=fila.minimo_retencion,
        tope=fila.tope,
        acumula=fila.acumula,
        base_minima=fila.base_minima,
        umbral_mensual=fila.umbral_mensual,
    )


async def reglas_de_versiones(
    session: AsyncSession, versiones: list[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[ReglaRetencionModel, Regla]]]:
    if not versiones:
        return {}
    filas = list(
        (
            await session.execute(
                select(ReglaRetencionModel).where(ReglaRetencionModel.version_id.in_(versiones))
            )
        ).scalars()
    )
    tramos: dict[uuid.UUID, list[TramoRetencionModel]] = {r.id: [] for r in filas}
    if filas:
        for t in (
            await session.execute(
                select(TramoRetencionModel)
                .where(TramoRetencionModel.regla_id.in_(list(tramos)))
                .order_by(TramoRetencionModel.desde)
            )
        ).scalars():
            tramos[t.regla_id].append(t)
    salida: dict[uuid.UUID, list[tuple[ReglaRetencionModel, Regla]]] = {}
    for r in filas:
        salida.setdefault(r.version_id, []).append((r, regla_de(r, tramos[r.id])))
    return salida


@dataclass(frozen=True, slots=True)
class _DelMes:
    """Lo ya pagado al proveedor en el mes, por retención y concepto: la base de cada retención
    practicada (aunque haya dado cero) y lo retenido."""

    base: dict[tuple[uuid.UUID, uuid.UUID | None], Decimal]
    retenido: dict[tuple[uuid.UUID, uuid.UUID | None], Decimal]


async def _del_mes(session: AsyncSession, proveedor: uuid.UUID, fecha: date) -> _DelMes:
    filas = (
        await session.execute(
            select(
                RetencionModel.tipo_id,
                RetencionModel.concepto_id,
                func.sum(RetencionModel.base),
                func.sum(RetencionModel.importe),
            )
            .join(PagoModel, PagoModel.id == RetencionModel.pago_id)
            .where(
                PagoModel.proveedor_id == proveedor,
                PagoModel.anulado.is_(False),
                extract("year", PagoModel.fecha) == fecha.year,
                extract("month", PagoModel.fecha) == fecha.month,
            )
            .group_by(RetencionModel.tipo_id, RetencionModel.concepto_id)
        )
    ).all()
    return _DelMes(
        {(t, c): Decimal(b) for t, c, b, _ in filas},
        {(t, c): Decimal(i) for t, c, _, i in filas},
    )


async def fichas_del_proveedor(
    session: AsyncSession, proveedor: uuid.UUID
) -> dict[uuid.UUID, ProveedorRetencionModel]:
    return {
        f.tipo_id: f
        for f in (
            await session.execute(
                select(ProveedorRetencionModel).where(
                    ProveedorRetencionModel.proveedor_id == proveedor
                )
            )
        ).scalars()
    }


async def exclusiones_vigentes(
    session: AsyncSession, proveedor: uuid.UUID, fecha: date
) -> dict[uuid.UUID, ExclusionRetencionModel]:
    """El certificado de exclusión vigente de cada retención (si hay más de uno, el mayor)."""
    salida: dict[uuid.UUID, ExclusionRetencionModel] = {}
    for e in (
        await session.execute(
            select(ExclusionRetencionModel).where(
                ExclusionRetencionModel.proveedor_id == proveedor,
                ExclusionRetencionModel.desde <= fecha,
                (ExclusionRetencionModel.hasta.is_(None))
                | (ExclusionRetencionModel.hasta >= fecha),
            )
        )
    ).scalars():
        actual = salida.get(e.tipo_id)
        if actual is None or e.porcentaje > actual.porcentaje:
            salida[e.tipo_id] = e
    return salida


def nombre_concepto(c: ConceptoRetencionModel) -> str:
    return f"{c.codigo} · {c.nombre}" if c.codigo else c.nombre


Eleccion = tuple[uuid.UUID | None, uuid.UUID | None]  # (concepto, condición)


def _elegir[T: (ConceptoRetencionModel, CondicionRetencionModel)](
    ofrecidos: list[T], pedido: uuid.UUID | None, habitual: uuid.UUID | None
) -> T | None:
    """Lo que eligió Tesorería; si no eligió, lo de la ficha del proveedor; si hay una sola
    opción, esa."""
    por_id = {o.id: o for o in ofrecidos}
    if pedido is not None:
        return por_id.get(pedido)
    if habitual is not None and habitual in por_id:
        return por_id[habitual]
    return ofrecidos[0] if len(ofrecidos) == 1 else None


@dataclass(frozen=True, slots=True)
class Sugerencia:
    """Una retención de un pago: lo elegido, la regla y la cuenta, o lo que falta para hacerla."""

    tipo: TipoRetencionModel
    version: VersionRetencionModel
    conceptos: list[ConceptoRetencionModel]
    condiciones: list[CondicionRetencionModel]
    concepto: ConceptoRetencionModel | None
    condicion: CondicionRetencionModel | None
    fila_regla: ReglaRetencionModel | None
    regla: Regla | None
    resultado: Resultado | None
    exclusion: ExclusionRetencionModel | None
    falta: str  # vacío si se pudo calcular

    @property
    def importe(self) -> Decimal:
        return self.resultado.importe if self.resultado is not None else Decimal("0.00")


@dataclass(frozen=True, slots=True)
class Calculo:
    """Retenciones de un pago a una fecha: con la versión vigente de cada una."""

    fecha: date
    sugeridas: list[Sugerencia]
    sin_vigencia: list[TipoRetencionModel]  # activas sin versión vigente o sin reglas
    pide_sin_iva: bool  # alguna regla elegida se calcula sin IVA o sobre el IVA
    importe_sin_iva: Decimal | None


async def calcular(
    session: AsyncSession,
    proveedor: uuid.UUID,
    fecha: date,
    total: Decimal,
    importe_sin_iva: Decimal | None,
    elecciones: dict[uuid.UUID, Eleccion] | None = None,
) -> Calculo:
    con, sin = await versiones_vigentes(session, fecha)
    fichas = await fichas_del_proveedor(session, proveedor)
    exclusiones = await exclusiones_vigentes(session, proveedor, fecha)
    elegidas = elecciones or {}
    armadas: list[
        tuple[
            Vigente,
            ConceptoRetencionModel | None,
            CondicionRetencionModel | None,
            tuple[ReglaRetencionModel, Regla] | None,
            str,
        ]
    ] = []
    for v in con:
        pedido_concepto, pedida_condicion = elegidas.get(v.tipo.id, (None, None))
        ficha = fichas.get(v.tipo.id)
        concepto = _elegir(
            v.conceptos, pedido_concepto, ficha.concepto_id if ficha is not None else None
        )
        condicion = _elegir(
            v.condiciones, pedida_condicion, ficha.condicion_id if ficha is not None else None
        )
        falta = ""
        par = None
        if concepto is None and condicion is None:
            falta = "Elegí el concepto y la condición del proveedor."
        elif concepto is None:
            falta = "Elegí el concepto."
        elif condicion is None:
            falta = "Elegí la condición del proveedor."
        else:
            par = v.reglas.get((concepto.id, condicion.id))
            if par is None:
                falta = (
                    f"La versión vigente no tiene regla para «{nombre_concepto(concepto)}» con "
                    f"«{condicion.nombre}»: cargala en Configuración o elegí otro concepto."
                )
        armadas.append((v, concepto, condicion, par, falta))
    pide = pide_importe_sin_iva([par[1].base for _, _, _, par, _ in armadas if par is not None])
    sin_iva = importe_sin_iva if pide else None
    mes = await _del_mes(session, proveedor, fecha)
    salida = []
    for v, concepto, condicion, par, falta in armadas:
        exclusion = exclusiones.get(v.tipo.id)
        resultado = None
        if par is not None and concepto is not None:
            _, regla = par
            clave = (v.tipo.id, concepto.id)
            resultado = calcular_regla(
                regla,
                base=base_de(regla.base, total, sin_iva),
                acumulado_previo=mes.base.get(clave, Decimal("0.00")),
                retenido_previo=mes.retenido.get(clave, Decimal("0.00")),
                exclusion=exclusion.porcentaje if exclusion is not None else Decimal("0"),
            )
        salida.append(
            Sugerencia(
                v.tipo,
                v.version,
                v.conceptos,
                v.condiciones,
                concepto,
                condicion,
                par[0] if par else None,
                par[1] if par else None,
                resultado,
                exclusion,
                falta,
            )
        )
    return Calculo(fecha, salida, sin, pide, sin_iva)


async def calcular_para_linea(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_linea: uuid.UUID,
    *,
    fecha: date,
    importe_sin_iva: str | None,
    elecciones: dict[uuid.UUID, Eleccion] | None = None,
) -> Calculo:
    """Recalcula las retenciones si Tesorería cambia la fecha del pago, el importe sin IVA o el
    concepto o la condición de alguna."""
    c = await circuito(session, alcance, id_pedido)
    if not c.acciones.pagar:
        raise SinPermisoTesoreria("Las retenciones del pago las calcula Tesorería al pagar.")
    fila = next((f for f in c.filas if f.linea.id == id_linea and f.pago is None), None)
    if fila is None:
        raise NoExiste("El renglón no existe o ya está pagado.")
    if fecha > _hoy():
        raise TesoreriaInvalida("La fecha del pago no puede ser posterior a hoy.")
    sin_iva = (
        leer_importe_sin_iva(importe_sin_iva, fila.linea.importe)
        if (importe_sin_iva or "").strip()
        else None
    )
    return await calcular(
        session, fila.linea.proveedor_id, fecha, fila.linea.importe, sin_iva, elecciones
    )


async def circuito(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_compromiso: uuid.UUID | None = None,
) -> Circuito:
    """Lo que pasó después de un compromiso (sin elegir uno, el primero que no está pagado).
    Controla que el usuario pueda ver el pedido."""
    e = await _estado_gasto(session, alcance, id_pedido)
    prev = e.preventiva
    vacio = Circuito(None, None, [], None, [], [], [], [], AccionesPago())
    if prev is None:
        return vacio
    todos = await etapas_de_compromisos(session, prev)
    if not todos:
        return vacio
    if id_compromiso is None:
        comp = next((c for c, et in todos if et != Etapa.PAGADA), todos[-1][0])
    else:
        elegido = next((c for c, _ in todos if c.id == id_compromiso), None)
        if elegido is None:
            raise NoExiste("El compromiso no es de esta compra.")
        comp = elegido
    lineas_comp = await _lineas_compromiso(session, comp)
    orden, anuladas = await _ordenes(session, comp)
    a = await acceso(session, alcance)
    oficina, actua = await expedientes.donde_esta(session, alcance, e.expediente.id)
    inter: list[IntervencionModel] = []
    filas: list[FilaPago] = []
    pagos_anulados: list[PagoModel] = []
    vigentes: dict[uuid.UUID, PagoModel] = {}
    lineas: list[LineaOrdenModel] = []
    rets: list[RetencionModel] = []
    datos: list[tuple[LineaOrdenModel, FacturaModel, str]] = []
    if orden is not None:
        inter = await _intervenciones(session, orden)
        pagos = await _pagos(session, orden)
        vigentes = {p.linea_id: p for p in pagos if not p.anulado}
        pagos_anulados = [p for p in pagos if p.anulado]
        rets = await _retenciones(session, list(vigentes.values()))
        datos = await _lineas(session, orden)
        lineas = [linea for linea, _, _ in datos]
    etapa = _etapa(orden, inter, vigentes, lineas)
    en_tesoreria = actua and oficina == a.config.oficina_tesoreria
    puede_pagar = en_tesoreria and etapa == Etapa.PAGO
    cuentas: list[CuentaModel] = []
    if orden is not None:
        hoy = _hoy()
        for linea, fac, cuit in datos:
            pago = vigentes.get(linea.id)
            calculo = (
                await calcular(session, linea.proveedor_id, hoy, linea.importe, None)
                if puede_pagar and pago is None
                else None
            )
            filas.append(
                FilaPago(
                    linea,
                    fac,
                    cuit,
                    pago,
                    [r for r in rets if pago is not None and r.pago_id == pago.id],
                    calculo,
                )
            )
        if puede_pagar:
            cuentas = await cuentas_activas(session)
    acciones = AccionesPago(
        orden=actua and oficina == a.oficina_contaduria and etapa == Etapa.ORDEN,
        anular_orden=actua
        and oficina == a.oficina_contaduria
        and orden is not None
        and not vigentes,
        intervencion=actua and oficina == a.oficina_auditoria and etapa == Etapa.INTERVENCION,
        pagar=puede_pagar,
        anular_pago=en_tesoreria and any(not p.recibo_numero for p in vigentes.values()),
        recibo=en_tesoreria and any(not p.recibo_numero for p in vigentes.values()),
    )
    return Circuito(
        etapa,
        comp,
        lineas_comp,
        orden,
        anuladas,
        inter,
        filas,
        pagos_anulados,
        acciones,
        cuentas,
        todos,
    )


async def _estado_gasto(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID
) -> gasto.EstadoGasto:
    try:
        return await gasto.estado(session, alcance, id_pedido)
    except gasto.NoExiste as exc:
        raise NoExiste(str(exc)) from exc
    except gasto.SinPermisoGasto as exc:
        raise SinPermisoTesoreria(str(exc)) from exc


async def cuentas_activas(session: AsyncSession) -> list[CuentaModel]:
    return list(
        (
            await session.execute(
                select(CuentaModel)
                .where(CuentaModel.activa.is_(True))
                .order_by(CuentaModel.banco, CuentaModel.numero)
            )
        ).scalars()
    )


# --- Pasos -------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Contexto:
    pedido: PedidoModel
    expediente: ExpedienteModel
    preventiva: PreventivaModel
    decreto: DecretoModel
    compromiso: CompromisoModel
    lineas_compromiso: list[LineaCompromisoModel]
    orden: OrdenPagoModel | None
    intervenciones: list[IntervencionModel]
    lineas: list[tuple[LineaOrdenModel, FacturaModel, str]]
    pagos: list[PagoModel]

    @property
    def vigentes(self) -> dict[uuid.UUID, PagoModel]:
        return {p.linea_id: p for p in self.pagos if not p.anulado}

    @property
    def etapa(self) -> Etapa:
        return _etapa(self.orden, self.intervenciones, self.vigentes, [x[0] for x in self.lineas])


async def _tomar(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    oficina: str,
    quien: str,
    id_compromiso: uuid.UUID | None,
) -> _Contexto:
    """Bloquea pedido, expediente y orden de pago y exige que el expediente esté recibido en la
    oficina del paso y que el usuario la integre. Exige el compromiso de gastos; si la compra
    tiene varios (entregas en partes), hay que decir cuál."""
    _exigir_participa(alcance)
    pedido = await session.get(PedidoModel, id_pedido, with_for_update=True, populate_existing=True)
    if pedido is None:
        raise NoExiste("El pedido no existe.")
    try:
        exp = await expedientes.tomar_en_oficina(session, alcance, pedido.expediente_id)
    except expedientes.NoExiste as exc:
        raise NoExiste(str(exc)) from exc
    except SinPermisoExpediente as exc:
        raise SinPermisoTesoreria(f"Esto lo hace {quien} con el expediente en su oficina.") from exc
    except ExpedienteInvalido as exc:
        raise TesoreriaInvalida(str(exc)) from exc
    if exp.oficina_actual != oficina:
        raise SinPermisoTesoreria(f"Esto lo hace {quien} con el expediente en su oficina.")
    prev = (
        await session.execute(
            select(PreventivaModel).where(
                PreventivaModel.pedido_id == pedido.id, PreventivaModel.anulada.is_(False)
            )
        )
    ).scalar_one_or_none()
    todos = [] if prev is None else await _compromisos(session, prev)
    if prev is None or not todos:
        raise TesoreriaInvalida(
            "Todavía no corresponde este paso: falta el compromiso de gastos (Contaduría)."
        )
    if id_compromiso is None and len(todos) > 1:
        raise TesoreriaInvalida("Esta compra tiene varios compromisos: elegí cuál.")
    comp = next((c for c in todos if id_compromiso is None or c.id == id_compromiso), None)
    if comp is None:
        raise NoExiste("El compromiso no es de esta compra.")
    lineas_comp = await _lineas_compromiso(session, comp)
    dec = (
        await session.execute(select(DecretoModel).where(DecretoModel.preventiva_id == prev.id))
    ).scalar_one()
    orden, _ = await _ordenes(session, comp, para_actualizar=True)
    inter = await _intervenciones(session, orden) if orden else []
    lineas = await _lineas(session, orden) if orden else []
    pagos = await _pagos(session, orden) if orden else []
    return _Contexto(pedido, exp, prev, dec, comp, lineas_comp, orden, inter, lineas, pagos)


def _anotar(
    session: AsyncSession,
    alcance: Alcance,
    exp: ExpedienteModel,
    contenido: str,
    fojas: int,
    minimo: int = 1,
) -> None:
    try:
        gasto._anotar(session, alcance, exp, contenido, fojas, minimo)
    except GastoInvalido as exc:
        raise TesoreriaInvalida(str(exc)) from exc


def _exigir_etapa(actual: Etapa, esperada: Etapa) -> None:
    if actual != esperada:
        raise TesoreriaInvalida(
            f"Todavía no corresponde este paso: {ETIQUETA_ETAPA[actual].lower()}."
        )


def _ref_orden(o: OrdenPagoModel) -> str:
    return f"orden de pago n.º {o.numero}/{o.anio} por {formatear_pesos(o.importe)}"


async def emitir_orden(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    medios: dict[uuid.UUID, str],
    vencimiento: date | None,
    fojas: int,
    id_compromiso: uuid.UUID | None = None,
) -> OrdenPagoModel:
    g = await gasto.configuracion(session)
    ctx = await _tomar(
        session, alcance, id_pedido, g.oficina_contaduria, "Contaduría", id_compromiso
    )
    _exigir_etapa(ctx.etapa, Etapa.ORDEN)
    hoy = _hoy()
    if vencimiento is not None and vencimiento < hoy:
        raise TesoreriaInvalida("La fecha de vencimiento de la obligación no puede ser pasada.")
    facturas = {
        f.id: f
        for f in (
            await session.execute(
                select(FacturaModel).where(
                    FacturaModel.id.in_([lc.factura_id for lc in ctx.lineas_compromiso])
                )
            )
        ).scalars()
    }
    cuits = {
        p.id: p.cuit
        for p in (
            await session.execute(
                select(ProveedorModel).where(
                    ProveedorModel.id.in_([f.proveedor_id for f in facturas.values()])
                )
            )
        ).scalars()
    }
    elegidos: dict[uuid.UUID, Medio] = {}
    for lc in ctx.lineas_compromiso:
        if lc.factura_id not in medios:
            raise TesoreriaInvalida(f"Elegí el medio de pago de {lc.proveedor_nombre}.")
        elegidos[lc.factura_id] = leer_medio(medios[lc.factura_id])
    total = sum((lc.importe for lc in ctx.lineas_compromiso), Decimal("0.00"))
    if total != ctx.compromiso.importe:
        raise TesoreriaInvalida("El compromiso no cuadra con sus renglones: avisá a sistemas.")
    numero = await siguiente_numero(session, "orden_pago", hoy.year)
    e = ctx.expediente
    renglones = []
    for lc in ctx.lineas_compromiso:
        f = facturas[lc.factura_id]
        renglones.append(
            f"{lc.proveedor_nombre} (CUIT {formatear_cuit(cuits.get(f.proveedor_id, ''))}, "
            f"{comprobante(f.tipo, f.punto_venta, f.numero)}): {formatear_pesos(lc.importe)}, "
            f"{ETIQUETA_MEDIO[elegidos[lc.factura_id]].lower()}"
        )
    detalle = "\n".join(renglones)
    cuerpo = (
        f"Afectación presupuestaria: orden de pago n.º {numero}/{hoy.year} del "
        f"{formatear_fecha(hoy)}. Expediente {identificacion(e.numero, e.letra, e.anio)}, "
        f"preventiva n.º {ctx.preventiva.numero}/{ctx.preventiva.anio}, compromiso n.º "
        f"{ctx.compromiso.numero}/{ctx.compromiso.anio}.\n"
        f"Por intermedio de Tesorería, páguese a los beneficiarios la cantidad de pesos "
        f"{pesos_en_letras(total)} ({formatear_pesos(total)}), de conformidad con lo dispuesto "
        f"por el decreto n.º {ctx.decreto.numero}/{ctx.decreto.anio}. El gasto se imputa a las "
        f"partidas presupuestarias que figuran en el expediente."
        + (
            f" Fecha de vencimiento de la obligación: {formatear_fecha(vencimiento)}."
            if vencimiento
            else ""
        )
        + f"\n{detalle}"
    )
    orden = OrdenPagoModel(
        id=uuid.uuid4(),
        anio=hoy.year,
        numero=numero,
        fecha=hoy,
        vencimiento=vencimiento,
        expediente_id=e.id,
        preventiva_id=ctx.preventiva.id,
        compromiso_id=ctx.compromiso.id,
        importe=total,
        texto=cuerpo[:LARGO_TEXTO],
        anulada=False,
        motivo_anulacion="",
        creada_por=_firma(alcance.actor),
        creada_en=ahora_utc(),
    )
    session.add(orden)
    await session.flush()
    for lc in ctx.lineas_compromiso:
        fac = facturas[lc.factura_id]
        session.add(
            LineaOrdenModel(
                id=uuid.uuid4(),
                orden_pago_id=orden.id,
                factura_id=fac.id,
                proveedor_id=fac.proveedor_id,
                proveedor_nombre=lc.proveedor_nombre,
                medio=elegidos[lc.factura_id].value,
                importe=lc.importe,
            )
        )
    _anotar(session, alcance, e, cuerpo, fojas)
    _evento(
        session,
        alcance.actor,
        "tesoreria.orden_pago",
        "orden_pago",
        str(orden.id),
        {
            "numero": f"{numero}/{hoy.year}",
            "compromiso": str(ctx.compromiso.id),
            "importe": str(total),
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("El compromiso ya tiene una orden de pago vigente.") from exc
    return orden


async def anular_orden(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    motivo: str,
    id_compromiso: uuid.UUID | None = None,
) -> OrdenPagoModel:
    g = await gasto.configuracion(session)
    ctx = await _tomar(
        session, alcance, id_pedido, g.oficina_contaduria, "Contaduría", id_compromiso
    )
    orden = ctx.orden
    if orden is None:
        raise TesoreriaInvalida("El expediente no tiene una orden de pago vigente.")
    if ctx.vigentes:
        raise TesoreriaInvalida(
            "Tesorería ya pagó parte de la orden: primero tiene que anular esos pagos."
        )
    try:
        m = validar_motivo(motivo)
    except GastoInvalido as exc:
        raise TesoreriaInvalida(str(exc)) from exc
    orden.anulada = True
    orden.motivo_anulacion = m
    orden.anulada_por = _firma(alcance.actor)
    orden.anulada_en = ahora_utc()
    _anotar(
        session,
        alcance,
        ctx.expediente,
        f"Se anula la {_ref_orden(orden)}. Motivo: {m}",
        0,
        minimo=0,
    )
    _evento(
        session,
        alcance.actor,
        "tesoreria.orden_pago.anulada",
        "orden_pago",
        str(orden.id),
        {"numero": f"{orden.numero}/{orden.anio}", "motivo": m},
    )
    await session.commit()
    return orden


async def intervenir(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    resultado: str,
    observaciones: str,
    fojas: int,
    id_compromiso: uuid.UUID | None = None,
) -> IntervencionModel:
    g = await gasto.configuracion(session)
    ctx = await _tomar(session, alcance, id_pedido, g.oficina_auditoria, "Auditoría", id_compromiso)
    _exigir_etapa(ctx.etapa, Etapa.INTERVENCION)
    orden = ctx.orden
    assert orden is not None
    try:
        res = ResultadoIntervencion(resultado)
    except ValueError as exc:
        raise TesoreriaInvalida("Elegí el dictamen de la intervención.") from exc
    obs = (observaciones or "").strip()
    try:
        if res != ResultadoIntervencion.FAVORABLE:
            obs = validar_texto(obs, "las observaciones", MINIMO_MOTIVO)
        elif len(obs) > LARGO_TEXTO:
            raise TesoreriaInvalida(
                f"Las observaciones no pueden superar {LARGO_TEXTO} caracteres."
            )
        hoy = _hoy()
        # Misma numeración que la intervención preventiva (en el expediente: 7301 y 7550).
        numero = await gasto._siguiente_numero(session, "intervencion", hoy.year)
    except GastoInvalido as exc:
        raise TesoreriaInvalida(str(exc)) from exc
    inter = IntervencionModel(
        id=uuid.uuid4(),
        anio=hoy.year,
        numero=numero,
        caracter="concomitante",
        fecha=hoy,
        preventiva_id=ctx.preventiva.id,
        orden_pago_id=orden.id,
        resultado=res.value,
        observaciones=obs,
        creada_por=_firma(alcance.actor),
        creada_en=ahora_utc(),
    )
    session.add(inter)
    _anotar(
        session,
        alcance,
        ctx.expediente,
        f"Auditoría Municipal: intervención n.º {numero} del {formatear_fecha(hoy)}, de carácter "
        f"concomitante, sobre la {_ref_orden(orden)}. Dictamen: {ETIQUETA_RESULTADO[res]}."
        + (f"\nObservaciones: {obs}" if obs else ""),
        fojas,
    )
    _evento(
        session,
        alcance.actor,
        "tesoreria.intervencion",
        "intervencion",
        str(inter.id),
        {"numero": f"{numero}/{hoy.year}", "orden_pago": str(orden.id), "resultado": res.value},
    )
    await session.commit()
    return inter


async def _bloquear_proveedor(session: AsyncSession, proveedor: uuid.UUID) -> None:
    """Dos pagos al mismo proveedor a la vez no pueden calcular el acumulado del mes con el
    mismo dato."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:clave))"),
        {"clave": f"tesoreria.proveedor.{proveedor}"},
    )


def _linea(ctx: _Contexto, id_linea: uuid.UUID) -> tuple[LineaOrdenModel, FacturaModel, str]:
    for x in ctx.lineas:
        if x[0].id == id_linea:
            return x
    raise TesoreriaInvalida("Elegí uno de los beneficiarios de la orden de pago.")


async def registrar_pago(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_linea: uuid.UUID,
    fecha: date,
    medio: str,
    id_cuenta: uuid.UUID,
    comprobante_pago: str,
    retenciones: dict[uuid.UUID, str],
    motivo_ajuste: str,
    fojas: int,
    importe_sin_iva: str | None = None,
    elecciones: dict[uuid.UUID, Eleccion] | None = None,
    id_compromiso: uuid.UUID | None = None,
) -> PagoModel:
    cfg = await configuracion(session)
    ctx = await _tomar(
        session, alcance, id_pedido, cfg.oficina_tesoreria, "Tesorería", id_compromiso
    )
    _exigir_etapa(ctx.etapa, Etapa.PAGO)
    orden = ctx.orden
    assert orden is not None
    linea, fac, cuit = _linea(ctx, id_linea)
    if linea.id in ctx.vigentes:
        raise TesoreriaInvalida(
            f"Ya está el pago a {linea.proveedor_nombre}: si hay un error, anulalo primero."
        )
    if fecha > _hoy():
        raise TesoreriaInvalida("La fecha del pago no puede ser posterior a hoy.")
    if fecha < orden.fecha:
        raise TesoreriaInvalida(
            f"La fecha del pago no puede ser anterior a la orden ({formatear_fecha(orden.fecha)})."
        )
    m = leer_medio(medio)
    nro = validar_comprobante(comprobante_pago, m)
    cuenta = await session.get(CuentaModel, id_cuenta)
    if cuenta is None or not cuenta.activa:
        raise TesoreriaInvalida("Elegí la cuenta del municipio desde la que se paga.")
    await _bloquear_proveedor(session, linea.proveedor_id)
    calculo = await calcular(session, linea.proveedor_id, fecha, linea.importe, None, elecciones)
    if calculo.pide_sin_iva:
        if not (importe_sin_iva or "").strip():
            raise TesoreriaInvalida(
                "Escribí el importe sin IVA de la factura: alguna retención vigente a la fecha "
                "del pago se calcula sin IVA o sobre el IVA."
            )
        calculo = await calcular(
            session,
            linea.proveedor_id,
            fecha,
            linea.importe,
            leer_importe_sin_iva(importe_sin_iva, linea.importe),
            elecciones,
        )
    conocidos = {s.tipo.id for s in calculo.sugeridas}
    if any(t not in conocidos for t in [*retenciones, *(elecciones or {})]):
        raise TesoreriaInvalida(
            "Una de las retenciones no está vigente a la fecha del pago: recargá la página."
        )
    for s in calculo.sugeridas:
        if s.falta:
            raise TesoreriaInvalida(f"{s.tipo.nombre}: {s.falta}")
    finales: list[tuple[Sugerencia, Decimal]] = []
    ajustada = False
    for s in calculo.sugeridas:
        valor = retenciones.get(s.tipo.id)
        monto = s.importe if valor is None else leer_monto(valor, f"la retención {s.tipo.nombre}")
        ajustada = ajustada or monto != s.importe
        finales.append((s, monto))
    motivo = (motivo_ajuste or "").strip()
    if ajustada:
        try:
            motivo = validar_motivo(motivo)
        except GastoInvalido as exc:
            raise TesoreriaInvalida(
                "Cambiaste el importe de una retención: escribí el motivo (por ejemplo, "
                "certificado de exclusión)."
            ) from exc
    total_ret = sum((monto for _, monto in finales), Decimal("0.00"))
    neto = exigir_neto(linea.importe, total_ret)
    pago = PagoModel(
        id=uuid.uuid4(),
        linea_id=linea.id,
        orden_pago_id=orden.id,
        proveedor_id=linea.proveedor_id,
        fecha=fecha,
        medio=m.value,
        cuenta_id=cuenta.id,
        comprobante=nro,
        importe=linea.importe,
        importe_sin_iva=calculo.importe_sin_iva,
        retenciones=total_ret,
        neto=neto,
        recibo_numero="",
        anulado=False,
        motivo_anulacion="",
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(pago)
    await session.flush()
    detalle_ret = []
    for s, monto in finales:
        r, regla = s.resultado, s.regla
        assert r is not None and regla is not None and s.concepto and s.condicion
        cert = await siguiente_numero(session, "certificado", fecha.year) if monto > 0 else None
        session.add(
            RetencionModel(
                id=uuid.uuid4(),
                pago_id=pago.id,
                tipo_id=s.tipo.id,
                version_id=s.version.id,
                base_calculo=regla.base.value,
                tipo_nombre=s.tipo.nombre,
                organismo=s.tipo.organismo,
                concepto_id=s.concepto.id,
                condicion_id=s.condicion.id,
                concepto_nombre=nombre_concepto(s.concepto),
                condicion_nombre=s.condicion.nombre,
                modo=regla.modo.value,
                alicuota=regla.alicuota,
                minimo_mensual=regla.minimo_no_sujeto,
                minimo_retencion=regla.minimo_retencion,
                tope=regla.tope,
                acumula=regla.acumula,
                base_minima=regla.base_minima,
                umbral_mensual=regla.umbral_mensual,
                exclusion=r.exclusion,
                detalle=r.detalle
                + (
                    f" Certificado de exclusión n.º {s.exclusion.numero}."
                    if s.exclusion is not None
                    else ""
                ),
                base=r.base,
                acumulado_previo=r.acumulado_previo,
                retenido_previo=r.retenido_previo,
                calculado=s.importe,
                importe=monto,
                motivo_ajuste=motivo if monto != s.importe else "",
                anio=fecha.year,
                certificado=cert,
            )
        )
        if monto > 0 and cert is not None:
            detalle_ret.append(
                f"{s.tipo.nombre}: {formatear_pesos(monto)} "
                f"(certificado n.º {numero_certificado(fecha.year, cert)})"
            )
        elif s.importe > 0:
            detalle_ret.append(f"{s.tipo.nombre}: sin retención")
    medio_txt = f"cheque n.º {nro}" if m == Medio.CHEQUE else f"transferencia n.º {nro}"
    cuerpo = (
        f"Tesorería: pago a {linea.proveedor_nombre} (CUIT {formatear_cuit(cuit)}) del "
        f"{formatear_fecha(fecha)} por la {_ref_orden(orden)}, "
        f"{comprobante(fac.tipo, fac.punto_venta, fac.numero)}. Importe "
        f"{formatear_pesos(linea.importe)}; retenciones {formatear_pesos(total_ret)}; neto "
        f"pagado {formatear_pesos(neto)} con {medio_txt} de la cuenta {cuenta.banco} "
        f"n.º {cuenta.numero}."
        + (f"\nRetenciones: {'; '.join(detalle_ret)}." if detalle_ret else "")
        + (f"\nMotivo del ajuste de retenciones: {motivo}" if ajustada else "")
    )
    _anotar(session, alcance, ctx.expediente, cuerpo, fojas)
    # El neto sale de la cuenta: entra solo al libro banco (si todo se retuvo, no hay egreso).
    if neto > 0:
        session.add(
            libro_banco.nuevo(
                cuenta_id=cuenta.id,
                fecha=fecha,
                tipo=Tipo.PAGO,
                importe=neto,
                concepto=f"Pago a {linea.proveedor_nombre} (orden de pago n.º "
                f"{orden.numero}/{orden.anio})",
                comprobante=f"{'Cheque' if m == Medio.CHEQUE else 'Transf.'} {nro}",
                origen=Origen.PAGO,
                firma=pago.creado_por,
                ahora=pago.creado_en,
                pago_id=pago.id,
            )
        )
    _evento(
        session,
        alcance.actor,
        "tesoreria.pago",
        "pago",
        str(pago.id),
        {
            "orden_pago": str(orden.id),
            "proveedor": str(linea.proveedor_id),
            "importe": str(linea.importe),
            "retenciones": str(total_ret),
            "neto": str(neto),
            "medio": m.value,
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(f"Ya está el pago a {linea.proveedor_nombre}.") from exc
    return pago


async def _pago_vigente(ctx: _Contexto, id_pago: uuid.UUID) -> PagoModel:
    for p in ctx.pagos:
        if p.id == id_pago and not p.anulado:
            return p
    raise NoExiste("El pago no existe o ya está anulado.")


async def anular_pago(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_pago: uuid.UUID,
    motivo: str,
    id_compromiso: uuid.UUID | None = None,
) -> PagoModel:
    cfg = await configuracion(session)
    ctx = await _tomar(
        session, alcance, id_pedido, cfg.oficina_tesoreria, "Tesorería", id_compromiso
    )
    pago = await _pago_vigente(ctx, id_pago)
    if pago.recibo_numero:
        raise TesoreriaInvalida("El pago ya tiene el recibo del proveedor: no se puede anular.")
    try:
        m = validar_motivo(motivo)
    except GastoInvalido as exc:
        raise TesoreriaInvalida(str(exc)) from exc
    linea = next(x[0] for x in ctx.lineas if x[0].id == pago.linea_id)
    pago.anulado = True
    pago.motivo_anulacion = m
    pago.anulado_por = _firma(alcance.actor)
    pago.anulado_en = ahora_utc()
    mov = await libro_banco.de_pago(session, pago.id)
    if mov is not None and not mov.anulado:
        try:
            await libro_banco.anular(
                session, mov, motivo=m, firma=pago.anulado_por, ahora=pago.anulado_en
            )
        except libro_banco.MovimientoConciliado as exc:
            raise TesoreriaInvalida(str(exc)) from exc
    _anotar(
        session,
        alcance,
        ctx.expediente,
        f"Tesorería: se anula el pago a {linea.proveedor_nombre} del "
        f"{formatear_fecha(pago.fecha)} ({pago.medio} n.º {pago.comprobante}) y sus "
        f"certificados de retención. Motivo: {m}",
        0,
        minimo=0,
    )
    _evento(
        session,
        alcance.actor,
        "tesoreria.pago.anulado",
        "pago",
        str(pago.id),
        {"motivo": m},
    )
    await session.commit()
    return pago


async def registrar_recibo(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_pago: uuid.UUID,
    numero: str,
    fecha: date,
    fojas: int,
    id_compromiso: uuid.UUID | None = None,
) -> PagoModel:
    cfg = await configuracion(session)
    ctx = await _tomar(
        session, alcance, id_pedido, cfg.oficina_tesoreria, "Tesorería", id_compromiso
    )
    pago = await _pago_vigente(ctx, id_pago)
    if pago.recibo_numero:
        raise TesoreriaInvalida("Ese pago ya tiene su recibo.")
    nro = validar_recibo(numero)
    if fecha > _hoy():
        raise TesoreriaInvalida("La fecha del recibo no puede ser posterior a hoy.")
    if fecha < pago.fecha:
        raise TesoreriaInvalida(
            f"La fecha del recibo no puede ser anterior al pago ({formatear_fecha(pago.fecha)})."
        )
    linea = next(x[0] for x in ctx.lineas if x[0].id == pago.linea_id)
    pago.recibo_numero = nro
    pago.recibo_fecha = fecha
    pago.recibo_por = _firma(alcance.actor)
    pago.recibo_en = ahora_utc()
    quedan = [
        x[0].proveedor_nombre
        for x in ctx.lineas
        if x[0].id != linea.id
        and (x[0].id not in ctx.vigentes or not ctx.vigentes[x[0].id].recibo_numero)
    ]
    _anotar(
        session,
        alcance,
        ctx.expediente,
        f"Tesorería: recibo n.º {nro} del {formatear_fecha(fecha)} de {linea.proveedor_nombre} "
        f"por el pago de {formatear_pesos(pago.importe)}."
        + (
            "" if quedan else f" Con este recibo queda cumplida la {_ref_orden(ctx.orden)}."  # type: ignore[arg-type]
        ),
        fojas,
    )
    _evento(
        session,
        alcance.actor,
        "tesoreria.recibo",
        "pago",
        str(pago.id),
        {"recibo": nro},
    )
    await session.commit()
    return pago


# --- Listados ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaOrden:
    orden: OrdenPagoModel
    expediente: ExpedienteModel
    pedido_id: uuid.UUID
    etapa: Etapa | None  # None si está anulada


async def listar_ordenes(
    session: AsyncSession, alcance: Alcance, *, anio: int, limite: int = 300
) -> list[FilaOrden]:
    _exigir_participa(alcance)
    consulta = (
        select(OrdenPagoModel, ExpedienteModel, PreventivaModel.pedido_id)
        .join(ExpedienteModel, ExpedienteModel.id == OrdenPagoModel.expediente_id)
        .join(PreventivaModel, PreventivaModel.id == OrdenPagoModel.preventiva_id)
        .where(OrdenPagoModel.anio == anio)
        .order_by(OrdenPagoModel.numero.desc())
        .limit(limite)
    )
    condicion = expedientes.condicion_visibles(alcance)
    if condicion is not None:
        consulta = consulta.where(condicion)
    salida = []
    for orden, exp, pedido_id in (await session.execute(consulta)).all():
        etapa = None
        if not orden.anulada:
            inter = await _intervenciones(session, orden)
            pagos = await _pagos(session, orden)
            lineas = [x[0] for x in await _lineas(session, orden)]
            etapa = _etapa(orden, inter, {p.linea_id: p for p in pagos if not p.anulado}, lineas)
        salida.append(FilaOrden(orden, exp, pedido_id, etapa))
    return salida


@dataclass(frozen=True, slots=True)
class DocumentoOrden:
    """La orden de pago para imprimir y firmar."""

    orden: OrdenPagoModel
    expediente: ExpedienteModel
    pedido_id: uuid.UUID
    preventiva: PreventivaModel
    compromiso: CompromisoModel
    decreto: DecretoModel
    lineas: list[tuple[LineaOrdenModel, FacturaModel, str]]
    letras: str


async def documento_orden(
    session: AsyncSession, alcance: Alcance, id_orden: uuid.UUID
) -> DocumentoOrden:
    _exigir_participa(alcance)
    orden = await session.get(OrdenPagoModel, id_orden)
    if orden is None:
        raise NoExiste("La orden de pago no existe.")
    try:
        await expedientes.exigir_visible(session, alcance, orden.expediente_id)
    except expedientes.NoExiste as exc:
        raise NoExiste(
            "La orden de pago no existe o su expediente no pasó por tu oficina."
        ) from exc
    exp = await session.get(ExpedienteModel, orden.expediente_id)
    prev = await session.get(PreventivaModel, orden.preventiva_id)
    comp = await session.get(CompromisoModel, orden.compromiso_id)
    assert exp is not None and prev is not None and comp is not None
    dec = (
        await session.execute(select(DecretoModel).where(DecretoModel.preventiva_id == prev.id))
    ).scalar_one()
    return DocumentoOrden(
        orden,
        exp,
        prev.pedido_id,
        prev,
        comp,
        dec,
        await _lineas(session, orden),
        pesos_en_letras(orden.importe),
    )


@dataclass(frozen=True, slots=True)
class FilaRetencion:
    retencion: RetencionModel
    pago: PagoModel
    proveedor_nombre: str
    cuit: str
    orden: OrdenPagoModel
    expediente: ExpedienteModel


def _exigir_ve_retenciones(a: AccesoTesoreria, que: str) -> None:
    if not a.ve_retenciones:
        raise SinPermisoTesoreria(
            f"{que} lo ven Tesorería, Contaduría, Auditoría y los administradores."
        )


async def retenciones_practicadas(
    session: AsyncSession, alcance: Alcance, *, anio: int, mes: int
) -> list[FilaRetencion]:
    """Retenciones con certificado del mes (pagos vigentes): base de la declaración jurada."""
    a = await acceso(session, alcance)
    _exigir_ve_retenciones(a, "El listado de retenciones")
    if not 1 <= mes <= 12:
        raise TesoreriaInvalida("Mes no válido.")
    filas = (
        await session.execute(
            select(
                RetencionModel,
                PagoModel,
                LineaOrdenModel.proveedor_nombre,
                ProveedorModel.cuit,
                OrdenPagoModel,
                ExpedienteModel,
            )
            .join(PagoModel, PagoModel.id == RetencionModel.pago_id)
            .join(LineaOrdenModel, LineaOrdenModel.id == PagoModel.linea_id)
            .join(ProveedorModel, ProveedorModel.id == PagoModel.proveedor_id)
            .join(OrdenPagoModel, OrdenPagoModel.id == PagoModel.orden_pago_id)
            .join(ExpedienteModel, ExpedienteModel.id == OrdenPagoModel.expediente_id)
            .where(
                PagoModel.anulado.is_(False),
                RetencionModel.importe > 0,
                extract("year", PagoModel.fecha) == anio,
                extract("month", PagoModel.fecha) == mes,
            )
            .order_by(RetencionModel.tipo_nombre, RetencionModel.certificado)
        )
    ).all()
    return [FilaRetencion(r, p, n, c, o, e) for r, p, n, c, o, e in filas]


async def certificado(
    session: AsyncSession, alcance: Alcance, id_retencion: uuid.UUID
) -> tuple[FilaRetencion, ConfiguracionModel, FacturaModel]:
    a = await acceso(session, alcance)
    _exigir_ve_retenciones(a, "El certificado de retención")
    fila = (
        await session.execute(
            select(
                RetencionModel,
                PagoModel,
                LineaOrdenModel.proveedor_nombre,
                ProveedorModel.cuit,
                OrdenPagoModel,
                ExpedienteModel,
                FacturaModel,
            )
            .join(PagoModel, PagoModel.id == RetencionModel.pago_id)
            .join(LineaOrdenModel, LineaOrdenModel.id == PagoModel.linea_id)
            .join(FacturaModel, FacturaModel.id == LineaOrdenModel.factura_id)
            .join(ProveedorModel, ProveedorModel.id == PagoModel.proveedor_id)
            .join(OrdenPagoModel, OrdenPagoModel.id == PagoModel.orden_pago_id)
            .join(ExpedienteModel, ExpedienteModel.id == OrdenPagoModel.expediente_id)
            .where(RetencionModel.id == id_retencion, RetencionModel.certificado.is_not(None))
        )
    ).one_or_none()
    if fila is None:
        raise NoExiste("El certificado no existe.")
    r, p, n, c, o, e, f = fila
    return FilaRetencion(r, p, n, c, o, e), a.config, f


__all__ = [
    "AccesoTesoreria",
    "Circuito",
    "FilaPago",
    "NoExiste",
    "Repetido",
    "SinPermisoTesoreria",
    "Sugerencia",
    "Vigente",
]
