"""La cuenta de cada contribuyente: lo que se le carga, las boletas y los planes de pago.

Una boleta es una liquidación de Rentas: la cobra la caja de Tesorería con su número y su código de
barras. Si algo está pago no se guarda acá: se mira en la caja cada vez.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.antenas.application.comun import (
    Acceso,
    NoExiste,
    criterios,
    evento,
    exigir,
    exigir_ver,
    siguiente,
    texto,
)
from municipal.modules.antenas.domain import reglas
from municipal.modules.antenas.domain.reglas import (
    ANUALES,
    CARGOS_PREVIOS,
    CERO,
    CIEN,
    ETIQUETA_CARGO,
    HAB,
    OBRA,
    AntenaInvalida,
    Cuota,
    EstadoCargo,
    Lugar,
    Modalidad,
    SistemaInteres,
    Tipo,
    TipoCargo,
    numero_plan,
)
from municipal.modules.antenas.infrastructure.models import (
    AntenaModel,
    BoletaCargoModel,
    BoletaModel,
    CargoModel,
    ConfiguracionModel,
    CuotaModel,
    PlanModel,
    TitularModel,
)
from municipal.modules.caja.domain.reglas import numero_recibo
from municipal.modules.caja.infrastructure.models import CobroModel, LiquidacionCobradaModel
from municipal.modules.gasto.application.servicio import _firma
from municipal.modules.identidad.domain.actor import Actor
from municipal.modules.rentas.application.liquidaciones import LineaNueva, pasos_de, registrar
from municipal.modules.rentas.application.servicio import hoy as _hoy
from municipal.modules.rentas.application.servicio import resolver_arancel, tarifa_vigente
from municipal.modules.rentas.domain.calculo import Tarifa, numero
from municipal.modules.rentas.domain.liquidacion import (
    Estado,
    Objeto,
    codigo_barras,
    estado,
    numero_visible,
)
from municipal.modules.rentas.infrastructure.models import LiquidacionLineaModel, LiquidacionModel
from municipal.shared.domain.dinero import importe
from municipal.shared.domain.tiempo import ahora_utc

GRUPO = "antenas"
GRUPO_OBRA = "construccion"
MORA = "interes:resarcitorio"
FINANCIACION = "interes:financiacion"
MORA_PLAN = "interes:mora_plan"
MAXIMO_CARGOS = 20


# --- Lectura -----------------------------------------------------------------------------------


@dataclass(slots=True)
class Boleta:
    liquidacion: LiquidacionModel
    estado: Estado
    recibo: str | None
    cobrada_el: date | None
    cuota_id: uuid.UUID | None
    cargos: list[uuid.UUID] = field(default_factory=list)

    @property
    def numero(self) -> str:
        return numero_visible(self.liquidacion.anio, self.liquidacion.numero)


@dataclass(slots=True)
class CuotaLeida:
    cuota: CuotaModel
    pagada: bool
    vencida: bool
    boleta: Boleta | None  # la que vale: la pagada o la que se puede pagar

    @property
    def importe(self) -> Decimal:
        return self.cuota.capital + self.cuota.interes


@dataclass(slots=True)
class PlanLeido:
    plan: PlanModel
    cuotas: list[CuotaLeida]

    @property
    def numero(self) -> str:
        return numero_plan(self.plan.anio, self.plan.numero)

    @property
    def situacion(self) -> str:
        if self.plan.baja_el is not None:
            return "baja"
        if all(c.pagada for c in self.cuotas):
            return "pagado"
        return "atrasado" if any(c.vencida for c in self.cuotas) else "al_dia"


@dataclass(slots=True)
class CargoLeido:
    cargo: CargoModel
    estado: EstadoCargo
    interes: Decimal  # a hoy
    boleta: Boleta | None
    plan: str | None

    @property
    def total(self) -> Decimal:
        return self.cargo.importe + self.interes


@dataclass(slots=True)
class Cuenta:
    """Toda la cuenta de uno o más contribuyentes, leída de una vez."""

    cargos: list[CargoLeido]
    planes: list[PlanLeido]
    boletas: list[Boleta]

    @property
    def vencida(self) -> Decimal:
        """Deuda vencida a hoy, con intereses. Las cuotas atrasadas van sin su mora."""
        cargos = sum((c.total for c in self.cargos if c.estado is EstadoCargo.VENCIDO), CERO)
        cuotas = sum(
            (
                c.importe
                for p in self.planes
                if p.situacion == "atrasado"
                for c in p.cuotas
                if c.vencida
            ),
            CERO,
        )
        return cargos + cuotas


async def _tasa(session: AsyncSession, codigo: str) -> Decimal | None:
    """None si la ordenanza de hoy no la trae: la cuenta se ve igual, sin interés."""
    try:
        tarifa, _ = await tarifa_vigente(session, _hoy())
        return tarifa[codigo]
    except ValueError:
        return None


async def leer_cuenta(session: AsyncSession, titulares: Collection[uuid.UUID] | None) -> Cuenta:
    """`None`: la de todos."""
    hoy = _hoy()
    qb = (
        select(BoletaModel, LiquidacionModel, CobroModel)
        .join(LiquidacionModel, LiquidacionModel.id == BoletaModel.liquidacion_id)
        .outerjoin(
            LiquidacionCobradaModel, LiquidacionCobradaModel.liquidacion_id == LiquidacionModel.id
        )
        .outerjoin(CobroModel, CobroModel.id == LiquidacionCobradaModel.cobro_id)
        .order_by(LiquidacionModel.anio.desc(), LiquidacionModel.numero.desc())
    )
    qc = select(CargoModel).order_by(CargoModel.anio, CargoModel.creado_en)
    qp = select(PlanModel).order_by(PlanModel.anio.desc(), PlanModel.numero.desc())
    qq = select(CuotaModel).join(PlanModel, PlanModel.id == CuotaModel.plan_id)
    qv = select(BoletaCargoModel).join(
        BoletaModel, BoletaModel.liquidacion_id == BoletaCargoModel.liquidacion_id
    )
    if titulares is not None:
        qb = qb.where(BoletaModel.titular_id.in_(titulares))
        qc = qc.where(CargoModel.titular_id.in_(titulares))
        qp = qp.where(PlanModel.titular_id.in_(titulares))
        qq = qq.where(PlanModel.titular_id.in_(titulares))
        qv = qv.where(BoletaModel.titular_id.in_(titulares))

    boletas: dict[uuid.UUID, Boleta] = {}
    for suelta, liq, cobro in (await session.execute(qb)).tuples():
        recibo = None if cobro is None else numero_recibo(cobro.anio, cobro.numero)
        e = estado(anulada=liq.anulada, cobrada=recibo is not None, vence_el=liq.vence_el, hoy=hoy)
        cobrada_el = None if cobro is None else cobro.fecha
        boletas[liq.id] = Boleta(liq, e, recibo, cobrada_el, suelta.cuota_id)
    for v in await session.scalars(qv):
        boletas[v.liquidacion_id].cargos.append(v.cargo_id)

    vigentes = [b for b in boletas.values() if b.estado in (Estado.COBRADA, Estado.PENDIENTE)]
    por_cargo: dict[uuid.UUID, Boleta] = {}
    por_cuota: dict[uuid.UUID, Boleta] = {}
    for b in vigentes:
        for id_cargo in b.cargos:
            if id_cargo not in por_cargo or b.estado is Estado.COBRADA:
                por_cargo[id_cargo] = b
        if b.cuota_id is not None and (b.cuota_id not in por_cuota or b.estado is Estado.COBRADA):
            por_cuota[b.cuota_id] = b

    cuotas: dict[uuid.UUID, list[CuotaLeida]] = defaultdict(list)
    for c in await session.scalars(qq.order_by(CuotaModel.numero)):
        suya = por_cuota.get(c.id)
        pagada = suya is not None and suya.estado is Estado.COBRADA
        cuotas[c.plan_id].append(CuotaLeida(c, pagada, not pagada and c.vence_el < hoy, suya))
    planes = [PlanLeido(p, cuotas[p.id]) for p in await session.scalars(qp)]
    por_plan = {p.plan.id: p for p in planes}

    tasa = await _tasa(session, MORA)
    cargos = []
    for x in await session.scalars(qc):
        plan = None if x.plan_id is None else por_plan[x.plan_id]
        suya = por_cargo.get(x.id)
        pagado = (suya is not None and suya.estado is Estado.COBRADA) or (
            plan is not None and plan.situacion == "pagado"
        )
        e_cargo = reglas.estado_cargo(
            anulado=x.anulado,
            pagado=pagado,
            en_plan=plan is not None and not pagado,
            vence_el=x.vence_el,
            hoy=hoy,
        )
        interes = CERO
        if e_cargo is EstadoCargo.VENCIDO and tasa is not None and x.vence_el is not None:
            interes = reglas.interes(x.importe, tasa, x.vence_el, hoy)
        cargos.append(CargoLeido(x, e_cargo, interes, suya, None if plan is None else plan.numero))
    return Cuenta(cargos, planes, list(boletas.values()))


# --- Cargos ------------------------------------------------------------------------------------


def _numero_escrito(n: Decimal) -> str:
    return str(n).replace(".", ",")


async def crear_cargo(
    session: AsyncSession,
    actor: Actor,
    antena: AntenaModel,
    tipo: TipoCargo,
    anio: int,
    tarifa: Tarifa,
    normas: str,
    *,
    concepto: str,
    cantidad: Decimal,
    vence_el: date | None,
) -> CargoModel:
    _, r = await resolver_arancel(session, tarifa, concepto, [_numero_escrito(cantidad)])
    detalle = ETIQUETA_CARGO[tipo] + (f" {anio}" if tipo is TipoCargo.ANUAL else "")
    x = CargoModel(
        id=uuid.uuid4(),
        antena_id=antena.id,
        titular_id=antena.titular_id,
        tipo=tipo.value,
        anio=anio,
        concepto_codigo=concepto,
        detalle=detalle,
        importe=r.total,
        vence_el=vence_el,
        # El vencimiento es el del cargo, que se configura: no el que trae escrito la tarifa.
        pasos=[p for p in pasos_de(r) if not (p["detalle"] or "").startswith("Vence el")],
        normas=normas[:300],
        plan_id=None,
        anulado=False,
        motivo_anulacion="",
        creado_en=ahora_utc(),
        creado_por=_firma(actor),
    )
    session.add(x)
    evento(
        session,
        actor,
        "cargo_creado",
        "cargo",
        x.id,
        {"antena": antena.numero, "tipo": tipo.value, "anio": anio, "importe": str(r.total)},
    )
    return x


async def _bloquear_antena(session: AsyncSession, id_antena: uuid.UUID) -> AntenaModel:
    x = await session.scalar(
        select(AntenaModel).where(AntenaModel.id == id_antena).with_for_update()
    )
    if x is None:
        raise NoExiste("Esa antena no existe.")
    return x


async def cargos_activos(session: AsyncSession, id_antena: uuid.UUID) -> list[CargoModel]:
    q = select(CargoModel).where(CargoModel.antena_id == id_antena, ~CargoModel.anulado)
    return list((await session.scalars(q)).all())


async def liquidar_habilitacion(session: AsyncSession, actor: Actor, id_antena: uuid.UUID) -> None:
    """Lo que se paga antes de habilitar: el registro y el derecho de construcción."""
    a = await exigir_ver(session, actor)
    exigir(a.emite, "liquidar la habilitación")
    x = await _bloquear_antena(session, id_antena)
    if x.estado != reglas.Estado.EN_TRAMITE:
        raise AntenaInvalida("Esa antena no está en trámite.")
    if not x.tipo:
        raise AntenaInvalida("Falta el tipo de estructura: de eso depende el importe.")
    hechos = {c.tipo for c in await cargos_activos(session, id_antena)}
    # Una red sobre postes no levanta estructura propia: la obra va solo si se cargó presupuesto.
    lleva_obra = x.tipo != Tipo.MICRO or x.presupuesto is not None
    if lleva_obra and x.presupuesto is None:
        raise AntenaInvalida(
            "Cargá el presupuesto de la obra: de ahí sale el derecho de construcción."
        )
    tarifa, normas = await tarifa_vigente(session, _hoy())
    nuevos = 0
    if TipoCargo.HABILITACION not in hechos:
        await crear_cargo(
            session,
            actor,
            x,
            TipoCargo.HABILITACION,
            _hoy().year,
            tarifa,
            normas,
            concepto=HAB[Tipo(x.tipo)],
            cantidad=Decimal(1),
            vence_el=None,
        )
        nuevos += 1
    if lleva_obra and x.presupuesto is not None and TipoCargo.OBRA not in hechos:
        await crear_cargo(
            session,
            actor,
            x,
            TipoCargo.OBRA,
            _hoy().year,
            tarifa,
            normas,
            concepto=OBRA,
            cantidad=x.presupuesto,
            vence_el=None,
        )
        nuevos += 1
    if not nuevos:
        raise AntenaInvalida("La habilitación de esta antena ya está liquidada.")
    await session.commit()


def tipo_de(x: AntenaModel) -> Tipo | None:
    return Tipo(x.tipo) if x.tipo else None


def lugar_de(x: AntenaModel) -> Lugar | None:
    return Lugar(x.lugar) if x.lugar else None


def concepto_de(x: AntenaModel, cfg: ConfiguracionModel) -> str:
    return reglas.concepto_anual(tipo_de(x), lugar_de(x), x.altura, criterios(cfg))


def vencimiento_anual(cfg: ConfiguracionModel, anio: int) -> date:
    return date(anio, cfg.vence_mes, cfg.vence_dia)


async def cargo_anual(
    session: AsyncSession,
    actor: Actor,
    cfg: ConfiguracionModel,
    x: AntenaModel,
    tarifa: Tarifa,
    normas: str,
    vence_el: date,
) -> CargoModel:
    return await crear_cargo(
        session,
        actor,
        x,
        TipoCargo.ANUAL,
        _hoy().year,
        tarifa,
        normas,
        concepto=concepto_de(x, cfg),
        cantidad=Decimal(x.equipos or 1),
        vence_el=vence_el,
    )


@dataclass(slots=True)
class RenglonAnual:
    antena: AntenaModel
    titular: str
    importe: Decimal | None
    problema: str


@dataclass(slots=True)
class Anual:
    anio: int
    vence_el: date
    renglones: list[RenglonAnual]
    ya_liquidadas: int

    @property
    def total(self) -> Decimal:
        return sum((r.importe for r in self.renglones if r.importe is not None), CERO)


async def _preparar_anual(
    session: AsyncSession, a: Acceso, tarifa: Tarifa, id_antena: uuid.UUID | None
) -> Anual:
    anio = _hoy().year
    q = (
        select(AntenaModel, TitularModel.nombre)
        .join(TitularModel, TitularModel.id == AntenaModel.titular_id)
        .where(AntenaModel.estado == reglas.Estado.HABILITADA.value)
        .order_by(AntenaModel.numero)
        .with_for_update(of=AntenaModel)
    )
    if id_antena is not None:
        q = q.where(AntenaModel.id == id_antena)
    con_cargo = set(
        await session.scalars(
            select(CargoModel.antena_id).where(
                CargoModel.tipo == TipoCargo.ANUAL.value,
                CargoModel.anio == anio,
                ~CargoModel.anulado,
            )
        )
    )
    renglones, hechas = [], 0
    for x, titular in (await session.execute(q)).tuples():
        if x.id in con_cargo:
            hechas += 1
            continue
        nueva = not x.existente and x.habilitada_el is not None and x.habilitada_el.year == anio
        if nueva and not a.config.alta_paga_anual:
            continue
        try:
            concepto = concepto_de(x, a.config)
            _, r = await resolver_arancel(session, tarifa, concepto, [str(x.equipos or 1)])
            renglones.append(RenglonAnual(x, titular, r.total, ""))
        except ValueError as exc:
            renglones.append(RenglonAnual(x, titular, None, str(exc)))
    return Anual(anio, vencimiento_anual(a.config, anio), renglones, hechas)


async def ver_anual(session: AsyncSession, actor: Actor) -> Anual:
    """Qué se cargaría, sin guardar nada."""
    a = await exigir_ver(session, actor)
    exigir(a.emite, "liquidar la inspección anual")
    tarifa, _ = await tarifa_vigente(session, _hoy())
    return await _preparar_anual(session, a, tarifa, None)


async def generar_anual(
    session: AsyncSession, actor: Actor, id_antena: uuid.UUID | None = None
) -> Anual:
    a = await exigir_ver(session, actor)
    exigir(a.emite, "liquidar la inspección anual")
    tarifa, normas = await tarifa_vigente(session, _hoy())
    r = await _preparar_anual(session, a, tarifa, id_antena)
    listas = [x for x in r.renglones if x.importe is not None]
    if not listas:
        motivo = next((x.problema for x in r.renglones), "No hay antenas para liquidar.")
        raise AntenaInvalida(motivo)
    for x in listas:
        await cargo_anual(session, actor, a.config, x.antena, tarifa, normas, r.vence_el)
    await session.commit()
    return r


async def cargar_deuda(
    session: AsyncSession,
    actor: Actor,
    id_antena: uuid.UUID,
    *,
    anio: int,
    monto: Decimal,
    al: date,
    aclaracion: str,
) -> None:
    """Un año que quedó sin pagar antes de 1908. El importe es el que se debe a la fecha `al`, y
    desde ahí corre el interés."""
    a = await exigir_ver(session, actor)
    exigir(a.deuda, "cargar deuda anterior")
    x = await _bloquear_antena(session, id_antena)
    hoy = _hoy()
    if not 2000 <= anio < hoy.year:
        raise AntenaInvalida("La deuda anterior es de un año ya terminado.")
    if al > hoy or al.year < anio:
        raise AntenaInvalida("La fecha del importe va desde el año de la deuda hasta hoy.")
    valor = importe(monto)
    if valor <= 0:
        raise AntenaInvalida("Escribí el importe de la deuda.")
    nota = texto(aclaracion, "la aclaración", 200)
    if any(
        c.anio == anio
        for c in await cargos_activos(session, x.id)
        if c.tipo in ("anual", "anterior")
    ):
        raise AntenaInvalida(f"Esta antena ya tiene cargado el año {anio}.")
    try:
        concepto = concepto_de(x, a.config)
    except AntenaInvalida:
        concepto = ANUALES[0]  # solo dice el rubro: el importe es el que se escribió
    c = CargoModel(
        id=uuid.uuid4(),
        antena_id=x.id,
        titular_id=x.titular_id,
        tipo=TipoCargo.ANTERIOR.value,
        anio=anio,
        concepto_codigo=concepto,
        detalle=f"Inspección anual {anio} (deuda anterior)",
        importe=valor,
        vence_el=al,
        pasos=[
            {
                "detalle": f"Importe cargado a mano, al {al:%d/%m/%Y}. {nota}".strip(),
                "importe": None,
                "articulo": "",
            }
        ],
        normas="",
        plan_id=None,
        anulado=False,
        motivo_anulacion="",
        creado_en=ahora_utc(),
        creado_por=_firma(actor),
    )
    session.add(c)
    evento(
        session,
        actor,
        "deuda_anterior_cargada",
        "cargo",
        c.id,
        {"antena": x.numero, "anio": anio, "importe": str(valor), "al": al.isoformat()},
    )
    await session.commit()


async def anular_cargo(
    session: AsyncSession, actor: Actor, id_cargo: uuid.UUID, motivo: str
) -> None:
    a = await exigir_ver(session, actor)
    exigir(a.anula, "anular lo cargado")
    c = await _bloquear_cargos(session, [id_cargo])
    x = c[0]
    leido = next(
        y for y in (await leer_cuenta(session, [x.titular_id])).cargos if y.cargo.id == id_cargo
    )
    if leido.estado not in (EstadoCargo.PENDIENTE, EstadoCargo.VENCIDO):
        raise AntenaInvalida("Ya está pago, en un plan o anulado: no se puede anular.")
    if leido.boleta is not None:
        raise AntenaInvalida(f"Primero anulá la boleta {leido.boleta.numero}.")
    x.anulado = True
    x.motivo_anulacion = texto(motivo, "el motivo", 300, minimo=3)
    evento(session, actor, "cargo_anulado", "cargo", x.id, {"motivo": x.motivo_anulacion})
    await session.commit()


# --- Boletas -----------------------------------------------------------------------------------


async def _bloquear_cargos(session: AsyncSession, ids: Collection[uuid.UUID]) -> list[CargoModel]:
    unicos = set(ids)
    filas = await session.scalars(
        select(CargoModel)
        .where(CargoModel.id.in_(unicos))
        .order_by(CargoModel.id)
        .with_for_update()
    )
    cargos = list(filas.all())
    if not cargos or len(cargos) != len(unicos):
        raise NoExiste("Elegí qué se va a pagar.")
    return cargos


async def _del_titular(session: AsyncSession, cargos: Sequence[CargoModel]) -> TitularModel:
    if len({c.titular_id for c in cargos}) != 1:
        raise AntenaInvalida("Todo tiene que ser del mismo contribuyente.")
    t = await session.get(TitularModel, cargos[0].titular_id)
    if t is None:  # lo impide la clave foránea
        raise NoExiste("Ese contribuyente no existe.")
    return t


def _paso(detalle: str, articulo: str = "") -> dict[str, str | None]:
    return {"detalle": detalle, "importe": None, "articulo": articulo}


async def _registrar_boleta(
    session: AsyncSession,
    actor: Actor,
    t: TitularModel,
    *,
    antenas: Sequence[AntenaModel],
    referencia: str,
    vence_el: date,
    normas: str,
    lineas: Sequence[LineaNueva],
    cuota_id: uuid.UUID | None,
) -> LiquidacionModel:
    catastro = antenas[0].nomenclatura if len(antenas) == 1 else ""
    liq = await registrar(
        session,
        actor,
        contribuyente=t.nombre,
        documento=t.cuit,
        objeto=Objeto.INMUEBLE if catastro else Objeto.NINGUNO,
        objeto_numero=catastro,
        referencia=referencia[:200],
        vence_el=vence_el,
        normas=normas,
        lineas=lineas,
    )
    session.add(BoletaModel(liquidacion_id=liq.id, titular_id=t.id, cuota_id=cuota_id))
    await session.flush()
    return liq


async def _antenas_de(session: AsyncSession, cargos: Sequence[CargoModel]) -> list[AntenaModel]:
    ids = {c.antena_id for c in cargos}
    q = select(AntenaModel).where(AntenaModel.id.in_(ids)).order_by(AntenaModel.numero)
    return list((await session.scalars(q)).all())


async def emitir_boleta(session: AsyncSession, actor: Actor, ids: Sequence[uuid.UUID]) -> uuid.UUID:
    a = await exigir_ver(session, actor)
    exigir(a.emite, "emitir boletas")
    if len(set(ids)) > MAXIMO_CARGOS:
        raise AntenaInvalida(f"Una boleta lleva hasta {MAXIMO_CARGOS} renglones: hacé más de una.")
    cargos = await _bloquear_cargos(session, ids)
    t = await _del_titular(session, cargos)
    leidos = [c for c in (await leer_cuenta(session, [t.id])).cargos if c.cargo.id in set(ids)]
    for c in leidos:
        if c.estado not in (EstadoCargo.PENDIENTE, EstadoCargo.VENCIDO):
            raise AntenaInvalida(f"«{c.cargo.detalle}» ya está pago, en un plan o anulado.")
        if c.boleta is not None:
            raise AntenaInvalida(
                f"«{c.cargo.detalle}» ya tiene la boleta {c.boleta.numero}, que se puede pagar "
                f"hasta el {c.boleta.liquidacion.vence_el:%d/%m/%Y}."
            )
    hoy = _hoy()
    # Vence con lo primero que vence: así el importe es el mismo hasta el último día.
    vence_el = min(
        hoy + timedelta(days=a.config.dias_boleta_vencida)
        if c.estado is EstadoCargo.VENCIDO
        else c.cargo.vence_el or hoy + timedelta(days=a.config.dias_boleta)
        for c in leidos
    )
    tarifa, normas = await tarifa_vigente(session, hoy)
    antenas = await _antenas_de(session, cargos)
    numeros = {x.id: x.numero for x in antenas}
    lineas: list[LineaNueva] = []
    for c in leidos:
        x = c.cargo
        nombre = f"Antena {numeros[x.antena_id]}: {x.detalle}"
        grupo = GRUPO_OBRA if x.tipo == TipoCargo.OBRA else GRUPO
        lineas.append(LineaNueva(x.concepto_codigo, grupo, nombre, x.importe, list(x.pasos)))
        if x.vence_el is None:
            continue
        mora = reglas.interes(x.importe, tarifa[MORA], x.vence_el, vence_el)
        if mora > 0:
            dias = (vence_el - x.vence_el).days
            paso = _paso(
                f"{dias} días desde el {x.vence_el:%d/%m/%Y}, al {numero(tarifa[MORA])} % anual",
                tarifa.art(MORA),
            )
            lineas.append(LineaNueva(MORA, GRUPO, f"Interés por mora: {nombre}", mora, [paso]))
    referencia = (
        f"Antena {antenas[0].numero}, {antenas[0].domicilio}"
        if len(antenas) == 1
        else "Antenas " + ", ".join(str(x.numero) for x in antenas)
    )
    usadas = dict.fromkeys([*(c.normas for c in cargos), normas])
    liq = await _registrar_boleta(
        session,
        actor,
        t,
        antenas=antenas,
        referencia=referencia,
        vence_el=vence_el,
        normas=" y ".join(n for n in usadas if n),
        lineas=lineas,
        cuota_id=None,
    )
    for x in cargos:
        session.add(BoletaCargoModel(liquidacion_id=liq.id, cargo_id=x.id))
    await session.commit()
    return liq.id


async def emitir_cuota(session: AsyncSession, actor: Actor, id_cuota: uuid.UUID) -> uuid.UUID:
    a = await exigir_ver(session, actor)
    exigir(a.emite, "emitir boletas")
    cuota = await session.get(CuotaModel, id_cuota)
    if cuota is None:
        raise NoExiste("Esa cuota no existe.")
    plan = await _bloquear_plan(session, cuota.plan_id)
    t = await session.get(TitularModel, plan.titular_id)
    cuenta = await leer_cuenta(session, [plan.titular_id])
    p = next(x for x in cuenta.planes if x.plan.id == plan.id)
    c = next(x for x in p.cuotas if x.cuota.id == id_cuota)
    if t is None or plan.baja_el is not None:
        raise AntenaInvalida("Ese plan está dado de baja.")
    if c.pagada:
        raise AntenaInvalida("Esa cuota ya está paga.")
    if c.boleta is not None:
        raise AntenaInvalida(
            f"Esa cuota ya tiene la boleta {c.boleta.numero}, que se puede pagar hasta el "
            f"{c.boleta.liquidacion.vence_el:%d/%m/%Y}."
        )
    cargos = list(await session.scalars(select(CargoModel).where(CargoModel.plan_id == plan.id)))
    hoy = _hoy()
    vence_el = hoy + timedelta(days=a.config.dias_boleta_vencida) if c.vencida else cuota.vence_el
    tarifa, normas = await tarifa_vigente(session, hoy)
    nombre = f"Plan {p.numero}, cuota {cuota.numero} de {len(p.cuotas)}"
    lineas = [
        LineaNueva(
            cargos[0].concepto_codigo,
            GRUPO,
            nombre,
            cuota.capital,
            [_paso("; ".join(x.detalle for x in cargos)[:500])],
        )
    ]
    if cuota.interes > 0:
        paso = _paso(f"Al {numero(plan.tasa)} % anual", tarifa.art(FINANCIACION))
        lineas.append(
            LineaNueva(FINANCIACION, GRUPO, f"Financiación: {nombre}", cuota.interes, [paso])
        )
    if c.vencida:
        mora = reglas.interes(c.importe, tarifa[MORA_PLAN], cuota.vence_el, vence_el)
        paso = _paso(
            f"{(vence_el - cuota.vence_el).days} días desde el {cuota.vence_el:%d/%m/%Y}, al "
            f"{numero(tarifa[MORA_PLAN])} % anual",
            tarifa.art(MORA_PLAN),
        )
        if mora > 0:
            lineas.append(LineaNueva(MORA_PLAN, GRUPO, f"Interés por mora: {nombre}", mora, [paso]))
    liq = await _registrar_boleta(
        session,
        actor,
        t,
        antenas=await _antenas_de(session, cargos),
        referencia=nombre,
        vence_el=vence_el,
        normas=normas,
        lineas=lineas,
        cuota_id=cuota.id,
    )
    await session.commit()
    return liq.id


@dataclass(slots=True)
class BoletaDetalle:
    boleta: Boleta
    titular: TitularModel
    lineas: list[LiquidacionLineaModel]
    codigo_barras: str
    puede_anular: bool


async def _boleta(session: AsyncSession, id_liq: uuid.UUID) -> tuple[TitularModel, Boleta]:
    b = await session.get(BoletaModel, id_liq)
    t = None if b is None else await session.get(TitularModel, b.titular_id)
    if b is None or t is None:
        raise NoExiste("Esa boleta no existe.")
    cuenta = await leer_cuenta(session, [t.id])
    return t, next(x for x in cuenta.boletas if x.liquidacion.id == id_liq)


async def ver_boleta(session: AsyncSession, actor: Actor, id_liq: uuid.UUID) -> BoletaDetalle:
    a = await exigir_ver(session, actor)
    t, b = await _boleta(session, id_liq)
    lineas = await session.scalars(
        select(LiquidacionLineaModel)
        .where(LiquidacionLineaModel.liquidacion_id == id_liq)
        .order_by(LiquidacionLineaModel.orden)
    )
    return BoletaDetalle(
        b,
        t,
        list(lineas.all()),
        codigo_barras(b.liquidacion.anio, b.liquidacion.numero),
        a.anula and b.estado is Estado.PENDIENTE,
    )


def _anular_liquidacion(
    session: AsyncSession, actor: Actor, liq: LiquidacionModel, motivo: str
) -> None:
    liq.anulada = True
    liq.motivo_anulacion = motivo
    liq.anulada_por = _firma(actor)
    liq.anulada_en = ahora_utc()
    evento(
        session,
        actor,
        "boleta_anulada",
        "liquidacion",
        liq.id,
        {"numero": numero_visible(liq.anio, liq.numero), "motivo": motivo},
    )


async def _bloquear_boletas(session: AsyncSession, ids: Collection[uuid.UUID]) -> None:
    """Las mismas filas que bloquea la caja al cobrar: después de esto, lo que se lee de la caja ya
    no cambia hasta confirmar."""
    if ids:
        await session.execute(
            select(LiquidacionModel.id)
            .where(LiquidacionModel.id.in_(ids))
            .order_by(LiquidacionModel.id)
            .with_for_update()
        )


async def anular_boleta(
    session: AsyncSession, actor: Actor, id_liq: uuid.UUID, motivo: str
) -> None:
    a = await exigir_ver(session, actor)
    exigir(a.anula, "anular boletas")
    await _bloquear_boletas(session, [id_liq])
    _, b = await _boleta(session, id_liq)
    if b.estado is Estado.COBRADA:
        raise AntenaInvalida(
            f"Ya se cobró con el recibo n.º {b.recibo}: primero Tesorería tiene que anular ese "
            "cobro."
        )
    if b.estado is Estado.ANULADA:
        raise AntenaInvalida("Esa boleta ya está anulada.")
    _anular_liquidacion(session, actor, b.liquidacion, texto(motivo, "el motivo", 300, minimo=3))
    await session.commit()


# --- Planes de pago ----------------------------------------------------------------------------


@dataclass(slots=True)
class Propuesta:
    titular: TitularModel
    cargos: list[CargoLeido]
    modalidad: Modalidad
    capital: Decimal
    interes_mora: Decimal
    quita: Decimal
    tasa: Decimal
    sistema: SistemaInteres
    cuotas: list[Cuota]
    normas: str
    boletas: list[Boleta]  # sin pagar, que se anulan al hacer el plan

    @property
    def total(self) -> Decimal:
        return sum((c.importe for c in self.cuotas), CERO)


async def _preparar_plan(
    session: AsyncSession,
    a: Acceso,
    ids: Sequence[uuid.UUID],
    modalidad: Modalidad,
    cantidad: int,
    primera: date | None,
) -> Propuesta:
    cargos = await _bloquear_cargos(session, ids)
    t = await _del_titular(session, cargos)
    cuenta = await leer_cuenta(session, [t.id])
    elegidos = [c for c in cuenta.cargos if c.cargo.id in set(ids)]
    boletas = {c.boleta.liquidacion.id: c.boleta for c in elegidos if c.boleta is not None}
    await _bloquear_boletas(session, boletas)
    if boletas:  # una se pudo cobrar entre la lectura y el bloqueo
        cuenta = await leer_cuenta(session, [t.id])
        elegidos = [c for c in cuenta.cargos if c.cargo.id in set(ids)]
    for c in elegidos:
        que = f"«{c.cargo.detalle}»"
        if c.cargo.tipo in CARGOS_PREVIOS:
            raise AntenaInvalida(f"{que} se paga antes de habilitar: no entra en un plan.")
        if c.estado not in (EstadoCargo.PENDIENTE, EstadoCargo.VENCIDO):
            raise AntenaInvalida(f"{que} ya está pago, en un plan o anulado.")
        if a.config.plan_solo_vencidas and c.estado is not EstadoCargo.VENCIDO:
            raise AntenaInvalida(f"{que} todavía no venció: el plan es para deuda vencida.")
    hoy = _hoy()
    tarifa, normas = await tarifa_vigente(session, hoy)
    capital = sum((c.cargo.importe for c in elegidos), CERO)
    mora = sum((c.interes for c in elegidos), CERO)
    sistema = SistemaInteres(a.config.sistema_interes)
    quita, tasa = CERO, CERO
    if modalidad is Modalidad.CONTADO:
        cantidad = 1
        quita = importe(mora * tarifa["plan:contado"] / CIEN)
        inicio = hoy + timedelta(days=a.config.dias_boleta_vencida)
    else:
        tope = min(int(tarifa["plan:normal_cuotas"]), a.config.cuotas_maximas)
        if not 1 <= cantidad <= tope:
            raise AntenaInvalida(f"El plan va de 1 a {tope} cuotas.")
        tasa = tarifa[FINANCIACION]
        inicio = primera or hoy + timedelta(days=a.config.dias_primera_cuota)
        limite = hoy + timedelta(days=max(31, a.config.dias_primera_cuota))
        if not hoy <= inicio <= limite:
            raise AntenaInvalida(
                f"La primera cuota vence entre el {hoy:%d/%m/%Y} y el {limite:%d/%m/%Y}."
            )
    cuotas = reglas.armar_cuotas(capital + mora - quita, cantidad, tasa, inicio, sistema)
    return Propuesta(
        t,
        elegidos,
        modalidad,
        capital,
        mora,
        quita,
        tasa,
        sistema,
        cuotas,
        normas,
        [c for c in cuenta.boletas if c.liquidacion.id in boletas],
    )


async def calcular_plan(
    session: AsyncSession,
    actor: Actor,
    ids: Sequence[uuid.UUID],
    modalidad: Modalidad,
    cantidad: int,
    primera: date | None,
) -> Propuesta:
    a = await exigir_ver(session, actor)
    exigir(a.planes, "armar planes de pago")
    return await _preparar_plan(session, a, ids, modalidad, cantidad, primera)


async def crear_plan(
    session: AsyncSession,
    actor: Actor,
    ids: Sequence[uuid.UUID],
    modalidad: Modalidad,
    cantidad: int,
    primera: date | None,
    total: Decimal,
) -> uuid.UUID:
    a = await exigir_ver(session, actor)
    exigir(a.planes, "armar planes de pago")
    p = await _preparar_plan(session, a, ids, modalidad, cantidad, primera)
    if p.total != total:
        raise AntenaInvalida("El importe cambió desde que lo calculaste. Volvé a calcular el plan.")
    hoy = _hoy()
    n = await siguiente(session, f"plan:{hoy.year}")
    plan = PlanModel(
        id=uuid.uuid4(),
        anio=hoy.year,
        numero=n,
        titular_id=p.titular.id,
        fecha=hoy,
        modalidad=modalidad.value,
        capital=p.capital,
        interes_mora=p.interes_mora,
        quita=p.quita,
        tasa=p.tasa,
        sistema_interes=p.sistema.value,
        baja_el=None,
        motivo_baja="",
        creado_en=ahora_utc(),
        creado_por=_firma(actor),
    )
    session.add(plan)
    await session.flush()
    for c in p.cuotas:
        session.add(
            CuotaModel(
                id=uuid.uuid4(),
                plan_id=plan.id,
                numero=c.numero,
                vence_el=c.vence_el,
                capital=c.capital,
                interes=c.interes,
            )
        )
    for x in p.cargos:
        x.cargo.plan_id = plan.id
    for b in p.boletas:
        # Una boleta puede tener además otra deuda que no entra en el plan: esa se emite de nuevo.
        _anular_liquidacion(
            session, actor, b.liquidacion, f"La deuda pasó al plan {numero_plan(hoy.year, n)}"
        )
    evento(
        session,
        actor,
        "plan_creado",
        "plan",
        plan.id,
        {
            "numero": numero_plan(hoy.year, n),
            "modalidad": modalidad.value,
            "cuotas": len(p.cuotas),
            "total": str(p.total),
        },
    )
    await session.commit()
    return plan.id


async def _bloquear_plan(session: AsyncSession, id_plan: uuid.UUID) -> PlanModel:
    p = await session.scalar(select(PlanModel).where(PlanModel.id == id_plan).with_for_update())
    if p is None:
        raise NoExiste("Ese plan no existe.")
    return p


@dataclass(slots=True)
class PlanDetalle:
    leido: PlanLeido
    titular: TitularModel
    cargos: list[CargoModel]
    antenas: list[AntenaModel]
    acceso: Acceso


async def ver_plan(session: AsyncSession, actor: Actor, id_plan: uuid.UUID) -> PlanDetalle:
    a = await exigir_ver(session, actor)
    plan = await session.get(PlanModel, id_plan)
    t = None if plan is None else await session.get(TitularModel, plan.titular_id)
    if plan is None or t is None:
        raise NoExiste("Ese plan no existe.")
    cuenta = await leer_cuenta(session, [t.id])
    q = select(CargoModel).where(CargoModel.plan_id == plan.id).order_by(CargoModel.anio)
    cargos = list((await session.scalars(q)).all())
    leido = next(p for p in cuenta.planes if p.plan.id == plan.id)
    return PlanDetalle(leido, t, cargos, await _antenas_de(session, cargos), a)


async def baja_plan(session: AsyncSession, actor: Actor, id_plan: uuid.UUID, motivo: str) -> None:
    """Sin cuotas pagas, la deuda vuelve como estaba. Con alguna paga, queda como deuda el capital
    de las que faltan."""
    a = await exigir_ver(session, actor)
    exigir(a.anula, "dar de baja un plan")
    plan = await _bloquear_plan(session, id_plan)
    if plan.baja_el is not None:
        raise AntenaInvalida("Ese plan ya está dado de baja.")

    async def leer() -> PlanLeido:
        cuenta = await leer_cuenta(session, [plan.titular_id])
        return next(p for p in cuenta.planes if p.plan.id == id_plan)

    p = await leer()
    pendientes = [
        c.boleta.liquidacion.id for c in p.cuotas if c.boleta is not None and not c.pagada
    ]
    await _bloquear_boletas(session, pendientes)
    p = await leer()
    if p.situacion == "pagado":
        raise AntenaInvalida("Ese plan ya está pago.")
    hoy = _hoy()
    plan.baja_el = hoy
    plan.motivo_baja = texto(motivo, "el motivo", 300, minimo=3)
    for c in p.cuotas:
        if c.boleta is not None and not c.pagada:
            _anular_liquidacion(session, actor, c.boleta.liquidacion, f"Baja del plan {p.numero}")
    cargos = list(await session.scalars(select(CargoModel).where(CargoModel.plan_id == plan.id)))
    if not any(c.pagada for c in p.cuotas):
        for x in cargos:
            x.plan_id = None
    else:
        faltan = [c for c in p.cuotas if not c.pagada]
        primero = min(cargos, key=lambda x: (x.anio, x.id))
        session.add(
            CargoModel(
                id=uuid.uuid4(),
                antena_id=primero.antena_id,
                titular_id=plan.titular_id,
                tipo=TipoCargo.SALDO_PLAN.value,
                anio=hoy.year,
                concepto_codigo=primero.concepto_codigo,
                detalle=f"Saldo del plan {p.numero}",
                importe=sum((c.cuota.capital for c in faltan), CERO),
                # Lo que se dejó de pagar lleva interés desde la primera cuota impaga; si el plan
                # estaba al día, desde la baja.
                vence_el=min(hoy, *(c.cuota.vence_el for c in faltan)),
                pasos=[_paso(f"Capital de {len(faltan)} cuotas sin pagar")],
                normas="",
                plan_id=None,
                anulado=False,
                motivo_anulacion="",
                creado_en=ahora_utc(),
                creado_por=_firma(actor),
            )
        )
    evento(session, actor, "plan_baja", "plan", plan.id, {"motivo": plan.motivo_baja})
    try:
        await session.commit()
    except IntegrityError as exc:  # el año volvió a cargarse mientras estaba en el plan
        await session.rollback()
        raise AntenaInvalida("Esa deuda ya está cargada otra vez. Recargá la pantalla.") from exc
