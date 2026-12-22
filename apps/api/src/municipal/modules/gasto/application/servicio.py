"""Casos de uso de la autorización del gasto: preventiva, factibilidad, intervención, dictamen y
decreto (etapa 8). Ver `domain/reglas.py`.

Quién hace qué: cada paso lo hace la oficina configurada (Contaduría, Secretaría de Hacienda,
Auditoría Municipal, Asesoría Letrada e Intendencia) mientras tiene el expediente, igual que el
resto del circuito. Cada paso agrega su actuación foliada al expediente y queda en
`auditoria.evento`, en la misma transacción. La configuración la cambian los administradores; lo
afectado antes del sistema y los próximos números, la oficina que corresponde o un administrador.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.compras.application import contratacion
from municipal.modules.compras.application import servicio as compras
from municipal.modules.compras.domain.reglas import CompraInvalida, EstadoPedido
from municipal.modules.compras.infrastructure.models import PedidoModel
from municipal.modules.contabilidad.infrastructure.models import PartidaModel
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import (
    ExpedienteInvalido,
    SinPermisoExpediente,
    identificacion,
)
from municipal.modules.expedientes.infrastructure.models import ExpedienteModel, OficinaModel
from municipal.modules.gasto.domain.reglas import (
    ETIQUETA_RESULTADO,
    LARGO_TEXTO,
    MINIMO_MOTIVO,
    NUMERO_MAXIMO,
    GastoInvalido,
    Paso,
    ResultadoIntervencion,
    exigir_paso,
    exigir_saldo,
    leer_afectado,
    partida_con_puntos,
    paso_actual,
    saldo_partida,
    validar_forma,
    validar_lineas,
    validar_motivo,
    validar_numero,
    validar_texto,
)
from municipal.modules.gasto.infrastructure.models import (
    AfectadoPrevioModel,
    CompromisoModel,
    ConfiguracionModel,
    DecretoModel,
    DictamenModel,
    FormaContratacionModel,
    IntervencionModel,
    LineaPreventivaModel,
    NumeradorModel,
    OrdenCompraModel,
    PreventivaModel,
)
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.modules.presupuesto.infrastructure.models import EjecucionHistoricaModel
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha, hoy_local


class NoExiste(LookupError):
    pass


class SinPermisoGasto(PermissionError):
    pass


class Repetido(ValueError):
    pass


TIPOS_NUMERADOR = ("preventiva", "intervencion", "compromiso", "orden_compra")


def _firma(actor: Actor) -> str:
    return (actor.nombre or actor.id)[:120]


def _hoy() -> date:
    return hoy_local(get_settings().municipio_timezone)


def _evento(
    session: AsyncSession,
    actor: Actor,
    accion: str,
    entidad: str,
    clave: str,
    datos: dict[str, Any],
) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=actor.id,
            accion=accion,
            entidad=entidad,
            entidad_id=clave[:80],
            datos={**datos, "actor_nombre": actor.nombre},
        ),
    )


# --- Configuración y acceso --------------------------------------------------------------------


async def configuracion(session: AsyncSession) -> ConfiguracionModel:
    fila = await session.get(ConfiguracionModel, 1)
    if fila is None:  # la migración siembra la fila
        raise NoExiste("Falta la configuración del gasto.")
    return fila


@dataclass(frozen=True, slots=True)
class AccesoGasto:
    config: ConfiguracionModel
    es_contaduria: bool
    es_hacienda: bool
    es_auditoria: bool
    es_legal: bool
    es_intendencia: bool
    es_suministro: bool
    es_compras: bool
    configura: bool


async def acceso(session: AsyncSession, alcance: Alcance) -> AccesoGasto:
    cfg = await configuracion(session)
    mias = alcance.oficinas
    oficina_compras = (await compras.configuracion(session)).oficina_compras
    return AccesoGasto(
        config=cfg,
        es_contaduria=cfg.oficina_contaduria in mias,
        es_hacienda=cfg.oficina_hacienda in mias,
        es_auditoria=cfg.oficina_auditoria in mias,
        es_legal=cfg.oficina_legal in mias,
        es_intendencia=cfg.oficina_intendencia in mias,
        es_suministro=cfg.oficina_suministro in mias,
        es_compras=oficina_compras in mias,
        configura=alcance.actor.puede(Permiso.CONFIGURAR),
    )


def _exigir_participa(alcance: Alcance) -> None:
    if not alcance.participa:
        raise SinPermisoGasto(expedientes.SIN_ACCESO)


async def actualizar_configuracion(
    session: AsyncSession, alcance: Alcance, oficinas: dict[str, str]
) -> ConfiguracionModel:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise SinPermisoGasto("Solo un administrador cambia qué oficina hace cada paso.")
    cfg = await configuracion(session)
    campos = (
        "oficina_contaduria",
        "oficina_hacienda",
        "oficina_auditoria",
        "oficina_legal",
        "oficina_intendencia",
        "oficina_suministro",
    )
    anterior = {c: getattr(cfg, c) for c in campos}
    for campo in campos:
        codigo = (oficinas.get(campo) or "").strip()
        of = await session.get(OficinaModel, codigo) if codigo else None
        if of is None or not of.activa:
            raise GastoInvalido("Elegí una oficina activa para cada paso.")
        setattr(cfg, campo, codigo)
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "gasto.configuracion",
        "configuracion",
        "1",
        {"anterior": anterior, "nueva": {c: getattr(cfg, c) for c in campos}},
    )
    await session.commit()
    return cfg


# --- Formas de contratación --------------------------------------------------------------------


async def listar_formas(
    session: AsyncSession, solo_activas: bool = False
) -> list[FormaContratacionModel]:
    consulta = select(FormaContratacionModel).order_by(FormaContratacionModel.nombre)
    if solo_activas:
        consulta = consulta.where(FormaContratacionModel.activa.is_(True))
    return list((await session.execute(consulta)).scalars())


def _exigir_configura(alcance: Alcance) -> None:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise SinPermisoGasto("Solo un administrador cambia las formas de contratación.")


async def crear_forma(
    session: AsyncSession, alcance: Alcance, *, nombre: str
) -> FormaContratacionModel:
    _exigir_configura(alcance)
    forma = FormaContratacionModel(
        id=uuid.uuid4(),
        nombre=validar_forma(nombre),
        activa=True,
        actualizado_en=ahora_utc(),
        actualizado_por=_firma(alcance.actor),
    )
    session.add(forma)
    _evento(
        session,
        alcance.actor,
        "gasto.forma.creada",
        "forma_contratacion",
        str(forma.id),
        {"nombre": forma.nombre},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe esa forma de contratación.") from exc
    return forma


async def actualizar_forma(
    session: AsyncSession, alcance: Alcance, id_forma: uuid.UUID, *, nombre: str, activa: bool
) -> FormaContratacionModel:
    _exigir_configura(alcance)
    forma = await session.get(FormaContratacionModel, id_forma)
    if forma is None:
        raise NoExiste("La forma de contratación no existe.")
    anterior = {"nombre": forma.nombre, "activa": forma.activa}
    forma.nombre = validar_forma(nombre)
    forma.activa = activa
    forma.actualizado_en = ahora_utc()
    forma.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "gasto.forma.actualizada",
        "forma_contratacion",
        str(forma.id),
        {"anterior": anterior, "nombre": forma.nombre, "activa": activa},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe esa forma de contratación.") from exc
    return forma


# --- Numeración --------------------------------------------------------------------------------


async def _siguiente_numero(session: AsyncSession, tipo: str, anio: int) -> int:
    await session.execute(
        insert(NumeradorModel).values(tipo=tipo, anio=anio, ultimo=0).on_conflict_do_nothing()
    )
    fila = await session.get(
        NumeradorModel, (tipo, anio), with_for_update=True, populate_existing=True
    )
    assert fila is not None
    fila.ultimo += 1
    if fila.ultimo > NUMERO_MAXIMO:
        raise GastoInvalido("Se agotó la numeración del año: revisá el próximo número.")
    return fila.ultimo


async def proximo_numero(session: AsyncSession, tipo: str, anio: int) -> int:
    fila = await session.get(NumeradorModel, (tipo, anio))
    return (fila.ultimo if fila else 0) + 1


async def fijar_proximo_numero(
    session: AsyncSession, alcance: Alcance, *, tipo: str, anio: int, proximo: int
) -> int:
    """Para seguir la numeración que trae Contaduría o Auditoría (por ejemplo, de la preventiva
    3007 en adelante). No puede ir por debajo de un número ya usado en el año."""
    if tipo not in TIPOS_NUMERADOR:
        raise GastoInvalido("Numeración no válida.")
    a = await acceso(session, alcance)
    quien, lo_es = {
        "intervencion": ("Auditoría", a.es_auditoria),
        "orden_compra": ("Compras", a.es_compras),
    }.get(tipo, ("Contaduría", a.es_contaduria))
    if not (a.configura or lo_es):
        raise SinPermisoGasto(f"Este número lo fija {quien} o un administrador.")
    if not 2000 <= anio <= 2100:
        raise GastoInvalido("Año no válido.")
    nombres = {
        "preventiva": "preventiva",
        "intervencion": "intervención",
        "compromiso": "compromiso",
        "orden_compra": "orden de compra",
    }
    validar_numero(proximo, "el próximo " + nombres[tipo])
    modelos: dict[str, Any] = {
        "preventiva": PreventivaModel,
        "intervencion": IntervencionModel,
        "compromiso": CompromisoModel,
        "orden_compra": OrdenCompraModel,
    }
    modelo = modelos[tipo]
    usado = await session.scalar(select(func.max(modelo.numero)).where(modelo.anio == anio)) or 0
    if proximo <= usado:
        raise GastoInvalido(
            f"El próximo número tiene que ser mayor que {usado}, el último usado en {anio}."
        )
    await session.execute(
        insert(NumeradorModel).values(tipo=tipo, anio=anio, ultimo=0).on_conflict_do_nothing()
    )
    fila = await session.get(
        NumeradorModel, (tipo, anio), with_for_update=True, populate_existing=True
    )
    assert fila is not None
    anterior = fila.ultimo + 1
    fila.ultimo = proximo - 1
    _evento(
        session,
        alcance.actor,
        "gasto.numeracion",
        "numerador",
        f"{tipo}/{anio}",
        {"anterior": anterior, "proximo": proximo},
    )
    await session.commit()
    return proximo


# --- Saldos por partida ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SaldoPartida:
    partida: PartidaModel
    credito_vigente: Decimal
    afectado_previo: Decimal
    preventivas: Decimal

    @property
    def saldo(self) -> Decimal:
        return saldo_partida(self.credito_vigente, self.afectado_previo, self.preventivas)


async def _preventivas_por_partida(
    session: AsyncSession, anio: int, partidas: Sequence[str] | None = None
) -> dict[str, Decimal]:
    consulta = (
        select(LineaPreventivaModel.partida_codigo, func.sum(LineaPreventivaModel.importe))
        .join(PreventivaModel, PreventivaModel.id == LineaPreventivaModel.preventiva_id)
        .where(PreventivaModel.anio == anio, PreventivaModel.anulada.is_(False))
        .group_by(LineaPreventivaModel.partida_codigo)
    )
    if partidas is not None:
        consulta = consulta.where(LineaPreventivaModel.partida_codigo.in_(list(partidas)))
    return {c: Decimal(t) for c, t in (await session.execute(consulta)).all()}


async def saldos(
    session: AsyncSession, alcance: Alcance, *, anio: int, partidas: Sequence[str] | None = None
) -> list[SaldoPartida]:
    """Partidas de gasto con crédito vigente cargado para el año."""
    _exigir_participa(alcance)
    consulta = (
        select(PartidaModel, EjecucionHistoricaModel.credito_vigente)
        .join(
            EjecucionHistoricaModel, EjecucionHistoricaModel.partida_codigo == PartidaModel.codigo
        )
        .where(
            EjecucionHistoricaModel.anio == anio,
            PartidaModel.tipo == "gasto",
            PartidaModel.activo.is_(True),
        )
        .order_by(PartidaModel.codigo)
    )
    if partidas is not None:
        consulta = consulta.where(PartidaModel.codigo.in_(list(partidas)))
    filas = (await session.execute(consulta)).all()
    codigos = [p.codigo for p, _ in filas]
    previos = {
        a.partida_codigo: a.importe
        for a in (
            await session.execute(
                select(AfectadoPrevioModel).where(
                    AfectadoPrevioModel.anio == anio,
                    AfectadoPrevioModel.partida_codigo.in_(codigos),
                )
            )
        ).scalars()
    }
    usadas = await _preventivas_por_partida(session, anio, codigos)
    return [
        SaldoPartida(
            partida=p,
            credito_vigente=Decimal(vigente),
            afectado_previo=previos.get(p.codigo, Decimal("0.00")),
            preventivas=usadas.get(p.codigo, Decimal("0.00")),
        )
        for p, vigente in filas
    ]


async def fijar_afectado_previo(
    session: AsyncSession, alcance: Alcance, *, partida: str, anio: int, importe: str
) -> SaldoPartida:
    a = await acceso(session, alcance)
    if not (a.es_contaduria or a.configura):
        raise SinPermisoGasto(
            "Lo afectado antes del sistema lo carga Contaduría o un administrador."
        )
    monto = leer_afectado(importe)
    await _bloquear_partidas(session, [partida])
    fila = await saldos(session, alcance, anio=anio, partidas=[partida])
    if not fila:
        raise NoExiste(f"La partida {partida} no tiene crédito vigente cargado para {anio}.")
    previo = await session.get(AfectadoPrevioModel, (partida, anio), with_for_update=True)
    anterior = previo.importe if previo else Decimal("0.00")
    if monto + fila[0].preventivas > fila[0].credito_vigente:
        raise GastoInvalido(
            "Con ese importe lo afectado supera el crédito vigente de la partida "
            f"({formatear_pesos(fila[0].credito_vigente)})."
        )
    if previo is None:
        previo = AfectadoPrevioModel(partida_codigo=partida, anio=anio, importe=monto)
        session.add(previo)
    previo.importe = monto
    previo.actualizado_en = ahora_utc()
    previo.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "gasto.afectado_previo",
        "partida",
        f"{partida}/{anio}",
        {"anterior": str(anterior), "importe": str(monto)},
    )
    await session.commit()
    return (await saldos(session, alcance, anio=anio, partidas=[partida]))[0]


async def _bloquear_partidas(session: AsyncSession, partidas: Sequence[str]) -> None:
    """Serializa las afectaciones de una misma partida (dos preventivas a la vez no pueden usar el
    mismo saldo). Bloqueo de la transacción, en orden para no trabarse entre sí."""
    for codigo in sorted(set(partidas)):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:clave))"),
            {"clave": f"gasto.partida.{codigo}"},
        )


# --- Estado de un pedido -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Acciones:
    preventiva: bool = False
    anular: bool = False
    factibilidad: bool = False
    intervencion: bool = False
    dictamen: bool = False
    decreto: bool = False


@dataclass(frozen=True, slots=True)
class EstadoGasto:
    pedido: PedidoModel
    expediente: ExpedienteModel
    adjudicacion: compras.Adjudicacion
    preventiva: PreventivaModel | None
    lineas: list[tuple[LineaPreventivaModel, PartidaModel]]
    anuladas: list[PreventivaModel]
    intervenciones: list[IntervencionModel]
    dictamenes: list[DictamenModel]
    decreto: DecretoModel | None
    paso: Paso
    acciones: Acciones


async def _vigente(
    session: AsyncSession, id_pedido: uuid.UUID, para_actualizar: bool = False
) -> PreventivaModel | None:
    consulta = select(PreventivaModel).where(
        PreventivaModel.pedido_id == id_pedido, PreventivaModel.anulada.is_(False)
    )
    if para_actualizar:
        consulta = consulta.with_for_update()
    return (await session.execute(consulta)).scalar_one_or_none()


async def _historial(
    session: AsyncSession, prev: PreventivaModel | None
) -> tuple[list[IntervencionModel], list[DictamenModel], DecretoModel | None]:
    if prev is None:
        return [], [], None
    inter = list(
        (
            await session.execute(
                select(IntervencionModel)
                .where(
                    IntervencionModel.preventiva_id == prev.id,
                    IntervencionModel.caracter == "preventiva",
                )
                .order_by(IntervencionModel.creada_en)
            )
        ).scalars()
    )
    dic = list(
        (
            await session.execute(
                select(DictamenModel)
                .where(DictamenModel.preventiva_id == prev.id)
                .order_by(DictamenModel.creado_en)
            )
        ).scalars()
    )
    dec = (
        await session.execute(select(DecretoModel).where(DecretoModel.preventiva_id == prev.id))
    ).scalar_one_or_none()
    return inter, dic, dec


def _paso(
    pedido: PedidoModel,
    prev: PreventivaModel | None,
    inter: list[IntervencionModel],
    dic: list[DictamenModel],
    dec: DecretoModel | None,
) -> Paso:
    ultima = ResultadoIntervencion(inter[-1].resultado) if inter else None
    vigente = bool(
        dic and dic[-1].conforme and (not inter or dic[-1].creado_en > inter[-1].creada_en)
    )
    return paso_actual(
        hay_preventiva=prev is not None,
        con_factibilidad=prev is not None and prev.factibilidad_en is not None,
        ultima_intervencion=ultima,
        dictamen_conforme_vigente=vigente,
        hay_decreto=dec is not None,
    )


async def estado(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> EstadoGasto:
    _exigir_participa(alcance)
    pedido = await session.get(PedidoModel, id_pedido)
    if pedido is None:
        raise NoExiste("El pedido no existe.")
    try:
        await expedientes.exigir_visible(session, alcance, pedido.expediente_id)
    except expedientes.NoExiste as exc:
        raise NoExiste("El pedido no existe o su expediente no pasó por tu oficina.") from exc
    exp = await session.get(ExpedienteModel, pedido.expediente_id)
    assert exp is not None
    adj = await compras.adjudicacion(session, pedido.id)
    prev = await _vigente(session, pedido.id)
    lineas: list[tuple[LineaPreventivaModel, PartidaModel]] = []
    if prev is not None:
        lineas = [
            (linea, partida)
            for linea, partida in (
                await session.execute(
                    select(LineaPreventivaModel, PartidaModel)
                    .join(PartidaModel, PartidaModel.codigo == LineaPreventivaModel.partida_codigo)
                    .where(LineaPreventivaModel.preventiva_id == prev.id)
                    .order_by(LineaPreventivaModel.partida_codigo)
                )
            ).all()
        ]
    anuladas = list(
        (
            await session.execute(
                select(PreventivaModel)
                .where(PreventivaModel.pedido_id == pedido.id, PreventivaModel.anulada.is_(True))
                .order_by(PreventivaModel.creada_en)
            )
        ).scalars()
    )
    inter, dic, dec = await _historial(session, prev)
    paso = _paso(pedido, prev, inter, dic, dec)
    oficina, actua = await expedientes.donde_esta(session, alcance, exp.id)
    cfg = await configuracion(session)
    adjudicado = pedido.estado == EstadoPedido.ADJUDICADO

    def puede(oficina_paso: str, esperado: Paso) -> bool:
        return actua and oficina == oficina_paso and adjudicado and paso == esperado

    acciones = Acciones(
        preventiva=puede(cfg.oficina_contaduria, Paso.PREVENTIVA),
        anular=actua and oficina == cfg.oficina_contaduria and prev is not None and dec is None,
        factibilidad=puede(cfg.oficina_hacienda, Paso.FACTIBILIDAD),
        intervencion=puede(cfg.oficina_auditoria, Paso.INTERVENCION),
        dictamen=puede(cfg.oficina_legal, Paso.DICTAMEN),
        decreto=puede(cfg.oficina_intendencia, Paso.DECRETO),
    )
    return EstadoGasto(pedido, exp, adj, prev, lineas, anuladas, inter, dic, dec, paso, acciones)


# --- Pasos -------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Contexto:
    pedido: PedidoModel
    expediente: ExpedienteModel
    adjudicacion: compras.Adjudicacion
    preventiva: PreventivaModel | None
    paso: Paso


async def _tomar(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, oficina: str, quien: str
) -> _Contexto:
    """Bloquea pedido y expediente y exige que el expediente esté recibido en la oficina del
    paso y que el usuario la integre."""
    _exigir_participa(alcance)
    pedido = await session.get(PedidoModel, id_pedido, with_for_update=True, populate_existing=True)
    if pedido is None:
        raise NoExiste("El pedido no existe.")
    try:
        exp = await expedientes.tomar_en_oficina(session, alcance, pedido.expediente_id)
    except expedientes.NoExiste as exc:
        raise NoExiste(str(exc)) from exc
    except SinPermisoExpediente as exc:
        raise SinPermisoGasto(f"Esto lo hace {quien} con el expediente en su oficina.") from exc
    except ExpedienteInvalido as exc:
        raise GastoInvalido(str(exc)) from exc
    if exp.oficina_actual != oficina:
        raise SinPermisoGasto(f"Esto lo hace {quien} con el expediente en su oficina.")
    if pedido.estado != EstadoPedido.ADJUDICADO:
        raise GastoInvalido("El pedido todavía no está adjudicado en el cuadro comparativo.")
    adj = await compras.adjudicacion(session, pedido.id)
    prev = await _vigente(session, pedido.id, para_actualizar=True)
    inter, dic, dec = await _historial(session, prev)
    return _Contexto(pedido, exp, adj, prev, _paso(pedido, prev, inter, dic, dec))


def _anotar(
    session: AsyncSession,
    alcance: Alcance,
    exp: ExpedienteModel,
    contenido: str,
    fojas: int,
    minimo: int = 1,
) -> None:
    if fojas < minimo:
        raise GastoInvalido(f"Las fojas que ocupa van de {minimo} a 500.")
    try:
        expedientes.anotar(session, alcance, exp, contenido[:LARGO_TEXTO], fojas)
    except ExpedienteInvalido as exc:
        raise GastoInvalido(str(exc)) from exc


def _referencia(prev: PreventivaModel) -> str:
    return f"preventiva n.º {prev.numero}/{prev.anio} por {formatear_pesos(prev.importe)}"


async def emitir_preventiva(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_forma: uuid.UUID,
    lineas: Sequence[tuple[str, str]],
    fojas: int,
) -> PreventivaModel:
    cfg = await configuracion(session)
    ctx = await _tomar(session, alcance, id_pedido, cfg.oficina_contaduria, "Contaduría")
    exigir_paso(ctx.paso, Paso.PREVENTIVA)
    # La que eligió Compras vale aunque después se haya dado de baja.
    try:
        elegida = await contratacion.exigir_misma_forma(session, ctx.pedido.id, id_forma)
    except CompraInvalida as exc:
        raise GastoInvalido(str(exc)) from exc
    forma = await session.get(FormaContratacionModel, id_forma)
    if forma is None or not (forma.activa or elegida):
        raise GastoInvalido("Elegí la forma de contratación.")
    total = ctx.adjudicacion.total
    if total <= 0:
        raise GastoInvalido("El cuadro comparativo no tiene nada adjudicado.")
    renglones = validar_lineas(lineas, total)
    hoy = _hoy()
    anio = hoy.year
    await _bloquear_partidas(session, [r.partida for r in renglones])
    disponibles = {
        s.partida.codigo: s
        for s in await saldos(session, alcance, anio=anio, partidas=[r.partida for r in renglones])
    }
    for r in renglones:
        partida = await session.get(PartidaModel, r.partida)
        if partida is None or partida.tipo != "gasto" or not partida.activo:
            raise GastoInvalido(f"La partida {r.partida} no es una partida de gasto activa.")
        if r.partida not in disponibles:
            raise GastoInvalido(
                f"La partida {r.partida} no tiene crédito vigente cargado para {anio}."
            )
        exigir_saldo(r.partida, r.importe, disponibles[r.partida].saldo)
    numero = await _siguiente_numero(session, "preventiva", anio)
    momento = ahora_utc()
    prev = PreventivaModel(
        id=uuid.uuid4(),
        anio=anio,
        numero=numero,
        fecha=hoy,
        expediente_id=ctx.expediente.id,
        pedido_id=ctx.pedido.id,
        forma_contratacion=forma.nombre,
        importe=total,
        anulada=False,
        motivo_anulacion="",
        creada_por=_firma(alcance.actor),
        creada_en=momento,
    )
    session.add(prev)
    await session.flush()
    detalle = []
    for r in renglones:
        saldo = disponibles[r.partida].saldo
        session.add(
            LineaPreventivaModel(
                preventiva_id=prev.id,
                partida_codigo=r.partida,
                saldo_previo=saldo,
                importe=r.importe,
            )
        )
        detalle.append(
            f"Partida {partida_con_puntos(r.partida)} "
            f"{disponibles[r.partida].partida.descripcion}: "
            f"saldo {formatear_pesos(saldo)}, importe {formatear_pesos(r.importe)}."
        )
    oficina = await session.get(OficinaModel, ctx.pedido.oficina_solicitante)
    e = ctx.expediente
    contenido = (
        f"Afectación presupuestaria: imputación preventiva n.º {numero}/{anio} del "
        f"{formatear_fecha(hoy)}. Expediente {identificacion(e.numero, e.letra, e.anio)}. "
        f"Forma de contratación: {forma.nombre}. "
        f"Solicita: {oficina.nombre if oficina else ctx.pedido.oficina_solicitante}. "
        f"Concepto: {ctx.expediente.asunto}.\n"
        + "\n".join(detalle)
        + f"\nTotal: {formatear_pesos(total)}."
    )
    _anotar(session, alcance, ctx.expediente, contenido, fojas)
    _evento(
        session,
        alcance.actor,
        "gasto.preventiva.emitida",
        "preventiva",
        str(prev.id),
        {
            "numero": f"{numero}/{anio}",
            "pedido": str(ctx.pedido.id),
            "importe": str(total),
            "partidas": {r.partida: str(r.importe) for r in renglones},
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:  # otra preventiva para el mismo pedido al mismo tiempo
        await session.rollback()
        raise Repetido("El pedido ya tiene una preventiva vigente.") from exc
    return prev


async def anular_preventiva(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, *, motivo: str
) -> PreventivaModel:
    cfg = await configuracion(session)
    ctx = await _tomar(session, alcance, id_pedido, cfg.oficina_contaduria, "Contaduría")
    prev = ctx.preventiva
    if prev is None:
        raise GastoInvalido("El pedido no tiene una preventiva vigente.")
    if ctx.paso == Paso.AUTORIZADO:
        raise GastoInvalido(
            "El gasto ya está autorizado por decreto: la preventiva no se puede anular."
        )
    m = validar_motivo(motivo)
    prev.anulada = True
    prev.motivo_anulacion = m
    prev.anulada_por = _firma(alcance.actor)
    prev.anulada_en = ahora_utc()
    _anotar(
        session,
        alcance,
        ctx.expediente,
        f"Se anula la imputación {_referencia(prev)} y se libera el saldo de sus partidas. "
        f"Motivo: {m}",
        0,
        minimo=0,
    )
    _evento(
        session,
        alcance.actor,
        "gasto.preventiva.anulada",
        "preventiva",
        str(prev.id),
        {"numero": f"{prev.numero}/{prev.anio}", "motivo": m},
    )
    await session.commit()
    return prev


async def dar_factibilidad(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, *, fojas: int
) -> PreventivaModel:
    cfg = await configuracion(session)
    ctx = await _tomar(
        session, alcance, id_pedido, cfg.oficina_hacienda, "la Secretaría de Hacienda"
    )
    exigir_paso(ctx.paso, Paso.FACTIBILIDAD)
    prev = ctx.preventiva
    assert prev is not None
    _anotar(
        session,
        alcance,
        ctx.expediente,
        "Con el visto bueno de la Secretaría de Hacienda, se informa que existe factibilidad "
        f"financiera para las presentes actuaciones ({_referencia(prev)}).",
        fojas,
        minimo=0,
    )
    prev.factibilidad_en = ahora_utc()
    prev.factibilidad_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "gasto.factibilidad",
        "preventiva",
        str(prev.id),
        {"numero": f"{prev.numero}/{prev.anio}"},
    )
    await session.commit()
    return prev


async def intervenir(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    resultado: str,
    observaciones: str,
    fojas: int,
) -> IntervencionModel:
    cfg = await configuracion(session)
    ctx = await _tomar(session, alcance, id_pedido, cfg.oficina_auditoria, "Auditoría")
    exigir_paso(ctx.paso, Paso.INTERVENCION)
    prev = ctx.preventiva
    assert prev is not None
    try:
        res = ResultadoIntervencion(resultado)
    except ValueError as exc:
        raise GastoInvalido("Elegí el dictamen de la intervención.") from exc
    obs = (observaciones or "").strip()
    if res != ResultadoIntervencion.FAVORABLE:
        obs = validar_texto(obs, "las observaciones", MINIMO_MOTIVO)
    elif len(obs) > LARGO_TEXTO:
        raise GastoInvalido(f"Las observaciones no pueden superar {LARGO_TEXTO} caracteres.")
    hoy = _hoy()
    numero = await _siguiente_numero(session, "intervencion", hoy.year)
    inter = IntervencionModel(
        id=uuid.uuid4(),
        anio=hoy.year,
        numero=numero,
        caracter="preventiva",
        fecha=hoy,
        preventiva_id=prev.id,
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
        f"preventivo, sobre la {_referencia(prev)}. Dictamen: {ETIQUETA_RESULTADO[res]}."
        + (f"\nObservaciones: {obs}" if obs else ""),
        fojas,
    )
    _evento(
        session,
        alcance.actor,
        "gasto.intervencion",
        "intervencion",
        str(inter.id),
        {"numero": f"{numero}/{hoy.year}", "preventiva": str(prev.id), "resultado": res.value},
    )
    await session.commit()
    return inter


async def dictaminar(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    conforme: bool,
    texto_dictamen: str,
    fojas: int,
) -> DictamenModel:
    cfg = await configuracion(session)
    ctx = await _tomar(session, alcance, id_pedido, cfg.oficina_legal, "Asesoría Letrada")
    exigir_paso(ctx.paso, Paso.DICTAMEN)
    prev = ctx.preventiva
    assert prev is not None
    cuerpo = validar_texto(texto_dictamen, "el dictamen", MINIMO_MOTIVO)
    hoy = _hoy()
    dic = DictamenModel(
        id=uuid.uuid4(),
        fecha=hoy,
        preventiva_id=prev.id,
        conforme=conforme,
        texto=cuerpo,
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(dic)
    _anotar(
        session,
        alcance,
        ctx.expediente,
        f"Asesoría Letrada, {formatear_fecha(hoy)}: "
        + (
            "corresponde continuar el trámite."
            if conforme
            else "no corresponde continuar el trámite."
        )
        + f"\n{cuerpo}",
        fojas,
    )
    _evento(
        session,
        alcance.actor,
        "gasto.dictamen",
        "dictamen",
        str(dic.id),
        {"preventiva": str(prev.id), "conforme": conforme},
    )
    await session.commit()
    return dic


async def registrar_decreto(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    numero: int,
    fecha: date,
    fojas: int,
) -> DecretoModel:
    cfg = await configuracion(session)
    ctx = await _tomar(session, alcance, id_pedido, cfg.oficina_intendencia, "Intendencia")
    exigir_paso(ctx.paso, Paso.DECRETO)
    prev = ctx.preventiva
    assert prev is not None
    validar_numero(numero, "decreto")
    if fecha > _hoy():
        raise GastoInvalido("La fecha del decreto no puede ser posterior a hoy.")
    if fecha < prev.fecha:
        raise GastoInvalido("La fecha del decreto no puede ser anterior a la preventiva.")
    adj = ctx.adjudicacion
    if adj.total != prev.importe:
        raise GastoInvalido(
            "Lo adjudicado ya no coincide con la preventiva: Contaduría tiene que anularla y "
            "hacer una nueva."
        )
    autoriza = "; ".join(
        f"a favor de {t.nombre} por {formatear_pesos(t.total)}" for t in adj.por_proveedor
    )
    cuerpo = (
        f"Decreto n.º {numero}/{fecha.year} del {formatear_fecha(fecha)}: "
        f"autoriza el gasto {autoriza}. "
        f"Total {formatear_pesos(adj.total)}, con la {_referencia(prev)}."
    )
    dec = DecretoModel(
        id=uuid.uuid4(),
        anio=fecha.year,
        numero=numero,
        fecha=fecha,
        preventiva_id=prev.id,
        texto=cuerpo,
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(dec)
    _anotar(session, alcance, ctx.expediente, cuerpo, fojas)
    _evento(
        session,
        alcance.actor,
        "gasto.decreto",
        "decreto",
        str(dec.id),
        {"numero": f"{numero}/{fecha.year}", "preventiva": str(prev.id), "total": str(adj.total)},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(
            f"El decreto n.º {numero}/{fecha.year} ya está registrado en otro expediente."
        ) from exc
    return dec


# --- Listado -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaPreventiva:
    preventiva: PreventivaModel
    expediente: ExpedienteModel
    paso: Paso


async def listar_preventivas(
    session: AsyncSession, alcance: Alcance, *, anio: int, limite: int = 300
) -> list[FilaPreventiva]:
    _exigir_participa(alcance)
    consulta = (
        select(PreventivaModel, ExpedienteModel)
        .join(ExpedienteModel, ExpedienteModel.id == PreventivaModel.expediente_id)
        .where(PreventivaModel.anio == anio)
        .order_by(PreventivaModel.numero.desc())
        .limit(limite)
    )
    condicion = expedientes.condicion_visibles(alcance)
    if condicion is not None:
        consulta = consulta.where(condicion)
    salida = []
    for prev, exp in (await session.execute(consulta)).all():
        if prev.anulada:
            paso = Paso.PREVENTIVA
        else:
            inter, dic, dec = await _historial(session, prev)
            pedido = await session.get(PedidoModel, prev.pedido_id)
            assert pedido is not None
            paso = _paso(pedido, prev, inter, dic, dec)
        salida.append(FilaPreventiva(prev, exp, paso))
    return salida
