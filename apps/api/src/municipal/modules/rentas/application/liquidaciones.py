"""Liquidación de aranceles: emitir, consultar, anular y lo que necesita la caja para cobrarla.

Quién:
- **Emite y anula**: la oficina de Rentas o un administrador, cualquier rubro; otra oficina, solo
  los rubros que tenga asignados en la configuración.
- **Ve**: Rentas, las oficinas de consulta y los administradores, todas; otra oficina, las que
  tienen algún arancel de sus rubros.
- **Cobra**: Tesorería, desde la caja (`caja.application.servicio`).

El importe queda fijo al emitir y vale hasta el vencimiento; después se hace otra con los valores
del día. El nombre y el documento de quien paga no van al registro de eventos.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from municipal.modules.caja.domain.reglas import numero_recibo
from municipal.modules.caja.infrastructure.models import (
    CobroModel,
    LineaCobroModel,
    LiquidacionCobradaModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.gasto.domain.reglas import GastoInvalido, validar_motivo
from municipal.modules.identidad.domain.actor import Actor
from municipal.modules.rentas.application.servicio import (
    Acceso,
    NoExiste,
    SinPermisoRentas,
    _tarifa,
    _vigentes,
    acceso,
    conceptos,
    resolver_arancel,
)
from municipal.modules.rentas.domain.calculo import Paso, Resultado, Tarifa, Vivienda
from municipal.modules.rentas.domain.catalogo import GRUPOS, RentasInvalida, TipoValor
from municipal.modules.rentas.domain.liquidacion import (
    ETIQUETA_OBJETO,
    MAXIMO_RENGLONES,
    PREFIJOS_CUIT_PERSONA,
    Estado,
    Objeto,
    dni_de,
    estado,
    leer_numero_liquidacion,
    numero_visible,
    validar_contribuyente,
    validar_documento,
    validar_objeto,
    validar_referencia,
)
from municipal.modules.rentas.domain.vigencia import fecha_de_trabajo
from municipal.modules.rentas.infrastructure.models import (
    ContribuyenteModel,
    LiquidacionLineaModel,
    LiquidacionModel,
    NumeradorModel,
)
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

POR_PAGINA = 50
MAXIMO_HISTORIAL = 20


@dataclass(frozen=True, slots=True)
class RenglonIn:
    codigo: str
    cantidades: Sequence[str]
    vivienda: Vivienda | None = None


@dataclass(frozen=True, slots=True)
class Fila:
    liquidacion: LiquidacionModel
    estado: Estado
    recibo: str | None


@dataclass(frozen=True, slots=True)
class Detalle:
    fila: Fila
    lineas: list[LiquidacionLineaModel]
    puede_anular: bool


async def _siguiente(session: AsyncSession, anio: int) -> int:
    consulta = (
        pg_insert(NumeradorModel)
        .values(anio=anio, ultimo=1)
        .on_conflict_do_update(
            index_elements=[NumeradorModel.anio], set_={"ultimo": NumeradorModel.ultimo + 1}
        )
        .returning(NumeradorModel.ultimo)
    )
    return int((await session.execute(consulta)).scalar_one())


@dataclass(frozen=True, slots=True)
class LineaNueva:
    concepto_codigo: str
    grupo: str
    nombre: str
    importe: Decimal
    pasos: list[dict[str, str | None]]


def pasos_de(r: Resultado) -> list[dict[str, str | None]]:
    """El cálculo como se guarda: los avisos van al final, como un paso más."""
    return [
        {
            "detalle": p.detalle,
            "importe": None if p.importe is None else str(p.importe),
            "articulo": p.articulo,
        }
        for p in [*r.pasos, *(Paso(aviso) for aviso in r.avisos)]
    ]


async def registrar(
    session: AsyncSession,
    actor: Actor,
    *,
    contribuyente: str,
    documento: str,
    objeto: Objeto,
    objeto_numero: str,
    referencia: str,
    vence_el: date,
    normas: str,
    lineas: Sequence[LineaNueva],
) -> LiquidacionModel:
    """Guarda la liquidación con su número, ya calculada. Los datos y los permisos los controla
    quien la llama, que también confirma la transacción."""
    hoy = fecha_de_trabajo(_hoy())
    liq = LiquidacionModel(
        id=uuid.uuid4(),
        anio=hoy.year,
        numero=await _siguiente(session, hoy.year),
        fecha=hoy,
        vence_el=vence_el,
        contribuyente=contribuyente,
        documento=documento,
        objeto=objeto.value,
        objeto_numero=objeto_numero,
        referencia=referencia,
        importe=sum((x.importe for x in lineas), Decimal("0.00")),
        normas=normas[:300],
        anulada=False,
        motivo_anulacion="",
        creada_por=_firma(actor),
        creada_en=ahora_utc(),
    )
    session.add(liq)
    await session.flush()
    for i, x in enumerate(lineas, start=1):
        session.add(
            LiquidacionLineaModel(
                liquidacion_id=liq.id,
                orden=i,
                concepto_codigo=x.concepto_codigo,
                grupo=x.grupo,
                nombre=x.nombre[:250],
                importe=x.importe,
                pasos=x.pasos,
            )
        )
    _evento(
        session,
        actor,
        "rentas.liquidacion_emitida",
        "liquidacion",
        str(liq.id),
        {
            "numero": numero_visible(liq.anio, liq.numero),
            "importe": str(liq.importe),
            "aranceles": [x.concepto_codigo for x in lineas],
        },
    )
    return liq


async def emitir(
    session: AsyncSession,
    alcance: Alcance,
    *,
    contribuyente: str,
    documento: str,
    objeto: Objeto,
    objeto_numero: str,
    referencia: str,
    renglones: Sequence[RenglonIn],
) -> LiquidacionModel:
    a = await acceso(session, alcance)
    if not a.rubros:
        raise SinPermisoRentas("Tu oficina no tiene aranceles para liquidar.")
    nombre = validar_contribuyente(contribuyente)
    doc = validar_documento(documento)
    numero_objeto = validar_objeto(objeto, objeto_numero)
    ref = validar_referencia(referencia)
    if not renglones:
        raise RentasInvalida("Agregá al menos un arancel.")
    if len(renglones) > MAXIMO_RENGLONES:
        raise RentasInvalida(f"Una liquidación lleva hasta {MAXIMO_RENGLONES} aranceles.")
    hoy = fecha_de_trabajo(_hoy())
    tarifa, _, normas = await _tarifa(session, a.config, hoy)
    calculados = []
    for i, x in enumerate(renglones, start=1):
        try:
            c, r = await resolver_arancel(session, tarifa, x.codigo, x.cantidades, x.vivienda)
        except RentasInvalida as exc:
            raise RentasInvalida(f"Renglón {i}: {exc}") from exc
        if c.grupo not in a.rubros:
            raise SinPermisoRentas(f"Tu oficina no liquida «{GRUPOS[c.grupo]}».")
        if r.total <= 0:
            raise RentasInvalida(f"Renglón {i}: el importe da cero, no hay nada para cobrar.")
        calculados.append((c, r))
    liq = await registrar(
        session,
        alcance.actor,
        contribuyente=nombre,
        documento=doc,
        objeto=objeto,
        objeto_numero=numero_objeto,
        referencia=ref,
        vence_el=hoy + timedelta(days=a.config.dias_vencimiento),
        normas=" y ".join(normas),
        lineas=[
            LineaNueva(c.codigo, c.grupo, c.nombre, r.total, pasos_de(r)) for c, r in calculados
        ],
    )
    await session.commit()
    return liq


def _visibles(a: Acceso) -> list[ColumnElement[bool]]:
    if a.ve_todas:
        return []
    return [
        exists().where(
            LiquidacionLineaModel.liquidacion_id == LiquidacionModel.id,
            LiquidacionLineaModel.grupo.in_(a.rubros),
        )
    ]


def _fila(liq: LiquidacionModel, anio: int | None, numero: int | None) -> Fila:
    recibo = None if anio is None or numero is None else numero_recibo(anio, numero)
    e = estado(anulada=liq.anulada, cobrada=recibo is not None, vence_el=liq.vence_el, hoy=_hoy())
    return Fila(liq, e, recibo)


async def listar(
    session: AsyncSession,
    alcance: Alcance,
    *,
    texto: str = "",
    cual: Estado | None = None,
    pagina: int = 1,
) -> tuple[list[Fila], int]:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoRentas("Tu oficina no consulta las liquidaciones de Rentas.")
    filtros = _visibles(a)
    buscado = " ".join(texto.split())
    if buscado:
        if (n := leer_numero_liquidacion(buscado)) is not None:
            filtros.append(and_(LiquidacionModel.anio == n[0], LiquidacionModel.numero == n[1]))
        else:
            digitos = "".join(ch for ch in buscado if ch.isdigit())  # el documento, entero
            filtros.append(
                or_(
                    LiquidacionModel.contribuyente.icontains(buscado, autoescape=True),
                    LiquidacionModel.referencia.icontains(buscado, autoescape=True),
                    LiquidacionModel.documento == digitos,
                    LiquidacionModel.objeto_numero.in_([digitos or buscado, buscado.upper()]),
                )
            )
    cobrada = LiquidacionCobradaModel.cobro_id.is_not(None)
    vencida = LiquidacionModel.vence_el < _hoy()
    if cual is not None:
        por_estado: dict[Estado, ColumnElement[bool]] = {
            Estado.ANULADA: and_(LiquidacionModel.anulada),
            Estado.COBRADA: and_(~LiquidacionModel.anulada, cobrada),
            Estado.VENCIDA: and_(~LiquidacionModel.anulada, ~cobrada, vencida),
            Estado.PENDIENTE: and_(~LiquidacionModel.anulada, ~cobrada, ~vencida),
        }
        filtros.append(por_estado[cual])
    base = (
        select(LiquidacionModel, CobroModel.anio, CobroModel.numero)
        .outerjoin(
            LiquidacionCobradaModel, LiquidacionCobradaModel.liquidacion_id == LiquidacionModel.id
        )
        .outerjoin(CobroModel, CobroModel.id == LiquidacionCobradaModel.cobro_id)
        .where(*filtros)
    )
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    filas = await session.execute(
        base.order_by(LiquidacionModel.anio.desc(), LiquidacionModel.numero.desc())
        .limit(POR_PAGINA)
        .offset((pagina - 1) * POR_PAGINA)
    )
    return [_fila(liq, anio, numero) for liq, anio, numero in filas], int(total or 0)


async def _lineas(session: AsyncSession, id_liq: uuid.UUID) -> list[LiquidacionLineaModel]:
    filas = await session.scalars(
        select(LiquidacionLineaModel)
        .where(LiquidacionLineaModel.liquidacion_id == id_liq)
        .order_by(LiquidacionLineaModel.orden)
    )
    return list(filas.all())


async def _recibo(session: AsyncSession, id_liq: uuid.UUID) -> tuple[int | None, int | None]:
    fila = (
        await session.execute(
            select(CobroModel.anio, CobroModel.numero)
            .join(LiquidacionCobradaModel, LiquidacionCobradaModel.cobro_id == CobroModel.id)
            .where(LiquidacionCobradaModel.liquidacion_id == id_liq)
        )
    ).first()
    return (None, None) if fila is None else (fila[0], fila[1])


async def detalle(session: AsyncSession, alcance: Alcance, id_liq: uuid.UUID) -> Detalle:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoRentas("Tu oficina no consulta las liquidaciones de Rentas.")
    liq = await session.scalar(
        select(LiquidacionModel).where(LiquidacionModel.id == id_liq, *_visibles(a))
    )
    if liq is None:
        raise NoExiste("Esa liquidación no existe.")
    lineas = await _lineas(session, id_liq)
    fila = _fila(liq, *await _recibo(session, id_liq))
    puede = fila.estado in (Estado.PENDIENTE, Estado.VENCIDA) and _liquida_todo(a, lineas)
    return Detalle(fila, lineas, puede)


def _liquida_todo(a: Acceso, lineas: list[LiquidacionLineaModel]) -> bool:
    return {x.grupo for x in lineas} <= a.rubros


async def anular(session: AsyncSession, alcance: Alcance, id_liq: uuid.UUID, motivo: str) -> None:
    a = await acceso(session, alcance)
    liq = await session.scalar(
        select(LiquidacionModel)
        .where(LiquidacionModel.id == id_liq, *_visibles(a))
        .with_for_update()
    )
    if liq is None or not a.ve:
        raise NoExiste("Esa liquidación no existe.")
    if not _liquida_todo(a, await _lineas(session, id_liq)):
        raise SinPermisoRentas("La anula la oficina que liquida esos aranceles o Rentas.")
    if liq.anulada:
        raise RentasInvalida("La liquidación ya está anulada.")
    anio, numero = await _recibo(session, id_liq)
    if anio is not None and numero is not None:
        raise RentasInvalida(
            f"Ya se cobró con el recibo n.º {numero_recibo(anio, numero)}: primero Tesorería tiene "
            "que anular ese cobro."
        )
    try:
        liq.motivo_anulacion = validar_motivo(motivo)
    except GastoInvalido as exc:
        raise RentasInvalida(str(exc)) from exc
    liq.anulada = True
    liq.anulada_por = _firma(alcance.actor)
    liq.anulada_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "rentas.liquidacion_anulada",
        "liquidacion",
        str(liq.id),
        {"numero": numero_visible(liq.anio, liq.numero), "motivo": liq.motivo_anulacion},
    )
    await session.commit()


# --- Historial de quien paga -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineaPago:
    concepto: str
    detalle: str
    importe: Decimal


@dataclass(frozen=True, slots=True)
class Pago:
    fecha: date
    recibo: str
    importe: Decimal
    lineas: list[LineaPago]


@dataclass(frozen=True, slots=True)
class Historial:
    nombre: str  # el último con que se lo cargó; vacío si no figura
    pagos: list[Pago]
    hay_mas_pagos: bool
    pendientes: list[Fila]
    solo_propios: bool  # la oficina ve nada más que sus aranceles


def _de_la_persona(columna: InstrumentedAttribute[str], documento: str) -> ColumnElement[bool]:
    """El mismo documento, o el DNI y el CUIT de la misma persona."""
    dni = dni_de(documento)
    if dni is None:
        return columna == documento
    return or_(
        columna.in_({documento, dni, dni.removeprefix("0")}),
        and_(
            func.length(columna) == 11,
            func.substr(columna, 1, 2).in_(PREFIJOS_CUIT_PERSONA),
            func.substr(columna, 3, 8) == dni,
        ),
    )


async def historial(session: AsyncSession, alcance: Alcance, documento: str) -> Historial:
    """Lo que ya pagó en la caja de 1908 y las liquidaciones que todavía puede pagar.

    Rentas, las oficinas de consulta y los administradores ven todos sus cobros; otra oficina,
    solo los aranceles de sus rubros. No incluye lo cobrado fuera de esta caja.
    """
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoRentas("Tu oficina no consulta las liquidaciones de Rentas.")
    doc = validar_documento(documento)
    a_su_nombre = _de_la_persona(LiquidacionModel.documento, doc)
    suyas = [a_su_nombre, *_visibles(a)]
    por_liquidacion = CobroModel.id.in_(
        select(LiquidacionCobradaModel.cobro_id)
        .join(LiquidacionModel, LiquidacionModel.id == LiquidacionCobradaModel.liquidacion_id)
        .where(*suyas)
    )
    # Con un arancel a su nombre alcanza, aunque lo haya pagado otra persona.
    propio = _de_la_persona(CobroModel.documento, doc)
    cobros = (
        await session.scalars(
            select(CobroModel)
            .where(
                ~CobroModel.anulado, or_(propio, por_liquidacion) if a.ve_todas else por_liquidacion
            )
            .order_by(CobroModel.fecha.desc(), CobroModel.anio.desc(), CobroModel.numero.desc())
            .limit(MAXIMO_HISTORIAL + 1)
        )
    ).all()
    hay_mas = len(cobros) > MAXIMO_HISTORIAL
    cobros = cobros[:MAXIMO_HISTORIAL]
    lineas = await _lineas_pagadas(session, a, [c.id for c in cobros], a_su_nombre)
    pendientes = await session.scalars(
        select(LiquidacionModel)
        .where(
            *suyas,
            ~LiquidacionModel.anulada,
            LiquidacionModel.vence_el >= _hoy(),
            ~exists().where(LiquidacionCobradaModel.liquidacion_id == LiquidacionModel.id),
        )
        .order_by(LiquidacionModel.vence_el, LiquidacionModel.numero)
        .limit(MAXIMO_HISTORIAL)
    )
    return Historial(
        nombre=await _nombre_conocido(session, a, doc, propio, suyas),
        pagos=[
            Pago(
                c.fecha,
                numero_recibo(c.anio, c.numero),
                sum((x.importe for x in lineas[c.id]), Decimal("0.00")),
                lineas[c.id],
            )
            for c in cobros
        ],
        hay_mas_pagos=hay_mas,
        pendientes=[_fila(x, None, None) for x in pendientes],
        solo_propios=not a.ve_todas,
    )


async def _lineas_pagadas(
    session: AsyncSession,
    a: Acceso,
    cobros: list[uuid.UUID],
    a_su_nombre: ColumnElement[bool],
) -> dict[uuid.UUID, list[LineaPago]]:
    salida: dict[uuid.UUID, list[LineaPago]] = {c: [] for c in cobros}
    if a.ve_todas:
        for x in await session.scalars(
            select(LineaCobroModel)
            .where(LineaCobroModel.cobro_id.in_(cobros))
            .order_by(LineaCobroModel.orden)
        ):
            boleta = f"Boleta n.º {x.boleta_numero}" if x.boleta_numero else ""
            detalle = " · ".join(t for t in (boleta, x.detalle) if t)
            salida[x.cobro_id].append(LineaPago(x.concepto_nombre, detalle, x.importe))
        return salida
    filas = await session.execute(
        select(LiquidacionCobradaModel.cobro_id, LiquidacionModel, LiquidacionLineaModel)
        .join(LiquidacionModel, LiquidacionModel.id == LiquidacionCobradaModel.liquidacion_id)
        .join(LiquidacionLineaModel, LiquidacionLineaModel.liquidacion_id == LiquidacionModel.id)
        .where(
            LiquidacionCobradaModel.cobro_id.in_(cobros),
            LiquidacionLineaModel.grupo.in_(a.rubros),
            a_su_nombre,
        )
        .order_by(LiquidacionModel.numero, LiquidacionLineaModel.orden)
    )
    for id_cobro, liq, linea in filas:
        detalle = f"Liquidación {numero_visible(liq.anio, liq.numero)}"
        salida[id_cobro].append(LineaPago(linea.nombre, detalle, linea.importe))
    return salida


async def _nombre_conocido(
    session: AsyncSession,
    a: Acceso,
    documento: str,
    propio: ColumnElement[bool],
    suyas: list[ColumnElement[bool]],
) -> str:
    if a.ve_todas and (
        cargado := await session.scalar(
            select(ContribuyenteModel.nombre).where(
                ContribuyenteModel.documento == (dni_de(documento) or documento)
            )
        )
    ):
        return cargado
    consultas = [
        select(LiquidacionModel.contribuyente, LiquidacionModel.creada_en)
        .where(*suyas, ~LiquidacionModel.anulada)
        .order_by(LiquidacionModel.creada_en.desc())
    ]
    if a.ve_todas:
        consultas.append(
            select(CobroModel.contribuyente, CobroModel.creado_en)
            .where(propio, ~CobroModel.anulado, CobroModel.contribuyente != "")
            .order_by(CobroModel.creado_en.desc())
        )
    encontrados = [f for q in consultas if (f := (await session.execute(q.limit(1))).first())]
    return max(encontrados, key=lambda f: f[1])[0] if encontrados else ""


# --- Para la caja (los permisos los controla la caja) ------------------------------------------


@dataclass(frozen=True, slots=True)
class ParaCobrar:
    liquidacion: LiquidacionModel
    numero: str
    objeto: str  # «Nomenclatura catastral 012…», o vacío
    por_rubro: list[tuple[str, Decimal]]  # rubro e importe, en el orden de los renglones


async def id_por_numero(session: AsyncSession, texto: str) -> uuid.UUID:
    n = leer_numero_liquidacion(texto)
    if n is None:
        raise RentasInvalida(
            "El número de liquidación va así: A-000012/2027. También podés leer su código "
            "de barras."
        )
    id_liq = await session.scalar(
        select(LiquidacionModel.id).where(
            LiquidacionModel.anio == n[0], LiquidacionModel.numero == n[1]
        )
    )
    if id_liq is None:
        raise RentasInvalida(f"No hay ninguna liquidación {numero_visible(*n)}.")
    return id_liq


async def para_cobrar(
    session: AsyncSession, id_liq: uuid.UUID, *, bloquear: bool = False
) -> ParaCobrar:
    """La liquidación, si hoy se puede cobrar. `bloquear` evita que se anule mientras se cobra."""
    liq = await session.get(LiquidacionModel, id_liq, with_for_update=bloquear)
    if liq is None:
        raise RentasInvalida("Esa liquidación no existe.")
    numero = numero_visible(liq.anio, liq.numero)
    fila = _fila(liq, *await _recibo(session, id_liq))
    if fila.estado is Estado.ANULADA:
        raise RentasInvalida(f"La liquidación {numero} está anulada.")
    if fila.estado is Estado.COBRADA:
        raise RentasInvalida(
            f"La liquidación {numero} ya se cobró en la caja (recibo n.º {fila.recibo})."
        )
    if fila.estado is Estado.VENCIDA:
        raise RentasInvalida(
            f"La liquidación {numero} venció el {formatear_fecha(liq.vence_el)}: Rentas tiene que "
            "hacer otra."
        )
    por_rubro: dict[str, Decimal] = {}
    for x in await _lineas(session, id_liq):
        por_rubro[x.grupo] = por_rubro.get(x.grupo, Decimal("0.00")) + x.importe
    objeto = f"{ETIQUETA_OBJETO[Objeto(liq.objeto)]} {liq.objeto_numero}".strip()
    return ParaCobrar(liq, numero, objeto, list(por_rubro.items()))


async def importes_fijos(session: AsyncSession, grupo: str, fecha: date) -> set[Decimal]:
    """Lo que valen en esa fecha los aranceles de un rubro que no dependen de cantidades
    (por ejemplo, el sellado general)."""
    valores = await _vigentes(session, fecha)
    if not {"utm", "redondeo", "minimo_liquidacion"} <= valores.keys():
        return set()
    t = Tarifa(valores)
    return {
        t.redondear(valores[c.codigo].valor * t["utm"])
        for c in await conceptos(session)
        if c.grupo == grupo
        and c.tipo == TipoValor.UTM.value
        and not c.multiplicadores
        and c.codigo in valores
    }
