"""Tipo de contratación de cada compra, pliegos, garantías y aviso de pedidos repetidos.

- Los valores de cada tipo los carga un administrador; sin topes vigentes no se controla nada.
- El tipo lo elige Compras mientras cotiza. Con topes cargados hace falta para adjudicar.
- Lo que la compra no cumple (tope, mínimo de presupuestos, pliego, garantía de oferta) exige un
  motivo, que queda en el expediente, o impide adjudicar: lo dice la regla de cada tipo.
- Las garantías las registra Compras aunque el expediente esté en otra oficina: se reciben y se
  devuelven cuando la compra ya siguió su camino.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.compras.application import servicio
from municipal.modules.compras.application.servicio import (
    ArchivoRecibido,
    NoExiste,
    SinPermisoCompras,
)
from municipal.modules.compras.domain.contratacion import (
    LARGO_DESCRIPCION_PLIEGO,
    LARGO_INSTRUMENTO,
    MAX_PLIEGOS,
    ClaseGarantia,
    Oferente,
    Regla,
    Tipo,
    articulos_en_comun,
    aviso_garantia_vencida,
    faltan_garantias,
    hay_control,
    leer_importe,
    observaciones,
    pasa_el_tope,
    regla_vigente,
    sugerir,
    validar_regla,
)
from municipal.modules.compras.domain.reglas import (
    CompraInvalida,
    EstadoPedido,
    exigir_estado,
    texto,
    validar_motivo,
)
from municipal.modules.compras.infrastructure.models import (
    ContratacionModel,
    GarantiaModel,
    InvitacionModel,
    ItemModel,
    PedidoModel,
    PliegoModel,
    SolicitudModel,
    TipoReglaModel,
)
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.infrastructure.models import ExpedienteModel
from municipal.modules.gasto.infrastructure.models import FormaContratacionModel
from municipal.modules.identidad.domain.actor import Permiso
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha, hoy_local

MAX_REPETIDOS = 20


def _hoy() -> date:
    return hoy_local(get_settings().municipio_timezone)


# --- Tipos y sus valores -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TipoCargado:
    forma: FormaContratacionModel
    reglas: list[Regla]  # de la más nueva a la más vieja
    vigente: Regla | None  # hoy


def _regla(f: TipoReglaModel) -> Regla:
    return Regla(
        vigente_desde=f.vigente_desde,
        tope=f.tope,
        sin_tope=f.sin_tope,
        minimo_presupuestos=f.minimo_presupuestos,
        lleva_pliego=f.lleva_pliego,
        garantia_oferta=f.garantia_oferta,
        garantia_oferta_pct=f.garantia_oferta_pct,
        garantia_cumplimiento=f.garantia_cumplimiento,
        garantia_cumplimiento_pct=f.garantia_cumplimiento_pct,
        norma=f.norma,
        impide_adjudicar=f.impide_adjudicar,
    )


def _datos(r: Regla | None) -> dict[str, object] | None:
    """Para la auditoría."""
    if r is None:
        return None
    return {
        "tope": str(r.tope) if r.tope is not None else None,
        "sin_tope": r.sin_tope,
        "minimo_presupuestos": r.minimo_presupuestos,
        "lleva_pliego": r.lleva_pliego,
        "garantia_oferta": r.garantia_oferta,
        "garantia_oferta_pct": str(r.garantia_oferta_pct) if r.garantia_oferta_pct else None,
        "garantia_cumplimiento": r.garantia_cumplimiento,
        "garantia_cumplimiento_pct": str(r.garantia_cumplimiento_pct)
        if r.garantia_cumplimiento_pct
        else None,
        "norma": r.norma,
        "impide_adjudicar": r.impide_adjudicar,
    }


async def listar_tipos(session: AsyncSession) -> list[TipoCargado]:
    formas = (
        await session.execute(
            select(FormaContratacionModel).order_by(FormaContratacionModel.nombre)
        )
    ).scalars()
    reglas: dict[uuid.UUID, list[Regla]] = {}
    for f in (
        await session.execute(select(TipoReglaModel).order_by(TipoReglaModel.vigente_desde.desc()))
    ).scalars():
        reglas.setdefault(f.forma_id, []).append(_regla(f))
    hoy = _hoy()
    return [
        TipoCargado(f, reglas.get(f.id, []), regla_vigente(reglas.get(f.id, []), hoy))
        for f in formas
    ]


def _en_fecha(tipos: Sequence[TipoCargado], fecha: date) -> list[Tipo]:
    """Los tipos activos con lo que exigían ese día."""
    return [
        Tipo(t.forma.id, t.forma.nombre, regla_vigente(t.reglas, fecha))
        for t in tipos
        if t.forma.activa
    ]


async def _exigir_forma(
    session: AsyncSession, alcance: Alcance, id_forma: uuid.UUID
) -> FormaContratacionModel:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise SinPermisoCompras("Solo un administrador cambia los tipos de contratación.")
    forma = await session.get(FormaContratacionModel, id_forma)
    if forma is None:
        raise NoExiste("El tipo de contratación no existe.")
    return forma


async def guardar_regla(
    session: AsyncSession, alcance: Alcance, id_forma: uuid.UUID, regla: Regla
) -> None:
    """Carga los valores que rigen desde una fecha; si esa fecha ya los tenía, los corrige."""
    forma = await _exigir_forma(session, alcance, id_forma)
    r = validar_regla(regla)
    fila = await session.get(TipoReglaModel, (forma.id, r.vigente_desde), with_for_update=True)
    antes = _datos(_regla(fila)) if fila is not None else None
    if fila is None:
        fila = TipoReglaModel(forma_id=forma.id, vigente_desde=r.vigente_desde)
        session.add(fila)
    fila.tope, fila.sin_tope = r.tope, r.sin_tope
    fila.minimo_presupuestos, fila.lleva_pliego = r.minimo_presupuestos, r.lleva_pliego
    fila.garantia_oferta, fila.garantia_oferta_pct = r.garantia_oferta, r.garantia_oferta_pct
    fila.garantia_cumplimiento = r.garantia_cumplimiento
    fila.garantia_cumplimiento_pct = r.garantia_cumplimiento_pct
    fila.norma, fila.impide_adjudicar = r.norma, r.impide_adjudicar
    fila.actualizado_en = ahora_utc()
    fila.actualizado_por = servicio._firma(alcance.actor)
    servicio._evento(
        session,
        alcance.actor,
        "compras.tipo.valores",
        "forma_contratacion",
        str(forma.id),
        {"desde": r.vigente_desde.isoformat(), "antes": antes, "despues": _datos(r)},
    )
    await session.commit()


async def quitar_regla(
    session: AsyncSession, alcance: Alcance, id_forma: uuid.UUID, desde: date
) -> None:
    forma = await _exigir_forma(session, alcance, id_forma)
    fila = await session.get(TipoReglaModel, (forma.id, desde))
    if fila is None:
        raise NoExiste("No hay valores cargados con esa fecha.")
    servicio._evento(
        session,
        alcance.actor,
        "compras.tipo.valores_quitados",
        "forma_contratacion",
        str(forma.id),
        {"desde": desde.isoformat(), "antes": _datos(_regla(fila))},
    )
    await session.delete(fila)
    await session.commit()


# --- Pedidos repetidos -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Repetido:
    pedido: PedidoModel
    asunto: str
    reservado: bool
    mismo_rubro: bool
    articulos: list[str]  # los que también están en este pedido
    importe: Decimal | None  # adjudicado o, si no, estimado


async def _repetidos(
    session: AsyncSession, alcance: Alcance, pedido: PedidoModel, dias: int | None
) -> list[Repetido]:
    """Otros pedidos confirmados de la misma oficina, cercanos en el tiempo, con el mismo rubro o
    algún artículo igual. Solo los que la persona puede ver."""
    if dias is None:
        return []
    margen = timedelta(days=dias)
    consulta = (
        select(PedidoModel, ExpedienteModel.asunto, ExpedienteModel.reservado)
        .join(ExpedienteModel, ExpedienteModel.id == PedidoModel.expediente_id)
        .where(
            PedidoModel.oficina_solicitante == pedido.oficina_solicitante,
            PedidoModel.id != pedido.id,
            PedidoModel.estado != EstadoPedido.BORRADOR,
            PedidoModel.fecha.between(pedido.fecha - margen, pedido.fecha + margen),
        )
        .order_by(PedidoModel.fecha.desc(), PedidoModel.numero.desc())
    )
    visibles = expedientes.condicion_visibles(alcance)
    if visibles is not None:
        consulta = consulta.where(visibles)
    candidatos = list((await session.execute(consulta)).tuples())
    if not candidatos:
        return []
    articulos: dict[uuid.UUID, list[str]] = {}
    for id_pedido, descripcion in (
        await session.execute(
            select(ItemModel.pedido_id, ItemModel.descripcion)
            .where(ItemModel.pedido_id.in_([pedido.id, *(p.id for p, _, _ in candidatos)]))
            .order_by(ItemModel.orden)
        )
    ).tuples():
        articulos.setdefault(id_pedido, []).append(descripcion)
    salida: list[Repetido] = []
    for p, asunto, reservado in candidatos:
        mismo_rubro = pedido.rubro_id is not None and p.rubro_id == pedido.rubro_id
        comunes = articulos_en_comun(articulos.get(pedido.id, []), articulos.get(p.id, []))
        if not mismo_rubro and not comunes:
            continue
        total = p.valor_estimado
        if p.estado == EstadoPedido.ADJUDICADO:
            total = (await servicio.adjudicacion(session, p.id)).total
        salida.append(Repetido(p, asunto, reservado, mismo_rubro, comunes, total))
        if len(salida) == MAX_REPETIDOS:
            break
    return salida


# --- La contratación de un pedido --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DetalleContratacion:
    pedido: PedidoModel
    elegida: ContratacionModel | None
    tipo: Tipo | None  # el elegido, con lo que exige
    importe: Decimal | None  # adjudicado, estimado o suma de los menores precios
    sugerido: Tipo | None
    control: bool  # hay topes vigentes: el tipo hace falta para adjudicar
    opciones: list[Tipo]
    observaciones: list[str]  # lo que hoy pediría motivo al adjudicar
    avisos: list[str]  # garantías que faltan o vencieron después de adjudicar
    repetidos: list[Repetido]
    dias_repetidos: int | None
    total_repetidos: Decimal | None  # este pedido más los repetidos
    pasan_juntos: bool  # juntos pasan el tope, y este solo no
    pliegos: list[PliegoModel]
    garantias: list[GarantiaModel]
    proveedores: dict[ClaseGarantia, list[Oferente]]  # quiénes pueden dejar cada garantía
    puede_elegir: bool
    puede_quitar_pliego: bool
    puede_garantias: bool


async def _pliegos(session: AsyncSession, id_pedido: uuid.UUID) -> list[PliegoModel]:
    consulta = (
        select(PliegoModel)
        .where(PliegoModel.pedido_id == id_pedido)
        .order_by(PliegoModel.subido_en, PliegoModel.id)
    )
    return list((await session.execute(consulta)).scalars())


async def _garantias(session: AsyncSession, id_pedido: uuid.UUID) -> list[GarantiaModel]:
    consulta = (
        select(GarantiaModel)
        .where(GarantiaModel.pedido_id == id_pedido)
        .order_by(GarantiaModel.creada_en, GarantiaModel.id)
    )
    return list((await session.execute(consulta)).scalars())


def _en_custodia(
    garantias: Sequence[GarantiaModel], clase: ClaseGarantia
) -> dict[uuid.UUID, Decimal]:
    salida: dict[uuid.UUID, Decimal] = {}
    for g in garantias:
        if g.clase == clase and g.devuelta_el is None:
            salida[g.proveedor_id] = salida.get(g.proveedor_id, Decimal("0.00")) + g.importe
    return salida


async def _oferentes(session: AsyncSession, pedido: PedidoModel) -> list[Oferente]:
    """Los que cotizaron, con el total de su presupuesto. Sin los que siguen cerrados."""
    presupuestos = await servicio._presupuestos(session, pedido.id)
    cuadro = servicio._cuadro(
        await servicio._items(session, pedido.id),
        presupuestos,
        await servicio._precios(session, [p.id for p in presupuestos]),
    )
    return [
        Oferente(
            p.proveedor_id,
            p.proveedor_nombre,
            cuadro.total_por_presupuesto.get(p.id, Decimal("0.00")),
        )
        for p in presupuestos
    ]


async def _cantidad(session: AsyncSession, id_pedido: uuid.UUID) -> int:
    """Presupuestos recibidos, también los que siguen cerrados: solo se cuentan."""
    return len(await servicio._presupuestos(session, id_pedido, con_cerrados=True))


async def _tipo_elegido(
    session: AsyncSession, id_pedido: uuid.UUID, tipos: Sequence[TipoCargado]
) -> tuple[ContratacionModel | None, Tipo | None]:
    elegida = await session.get(ContratacionModel, id_pedido, populate_existing=True)
    if elegida is None:
        return None, None
    t = next(t for t in tipos if t.forma.id == elegida.forma_id)  # clave foránea
    return elegida, Tipo(t.forma.id, t.forma.nombre, regla_vigente(t.reglas, elegida.fecha))


def _justificado(elegida: ContratacionModel, tipo: Tipo) -> bool:
    """Al elegir el tipo ya se sabía que pasaba el tope y se escribió el motivo. Si la regla impide
    adjudicar sin cumplir, el motivo no alcanza."""
    if tipo.regla is not None and tipo.regla.impide_adjudicar:
        return False
    return bool(elegida.motivo) and pasa_el_tope(tipo.regla, elegida.importe)


async def _importe(
    session: AsyncSession, pedido: PedidoModel, items: Sequence[ItemModel]
) -> Decimal | None:
    if pedido.estado == EstadoPedido.ADJUDICADO:
        return (await servicio.adjudicacion(session, pedido.id)).total
    if pedido.valor_estimado is not None:
        return pedido.valor_estimado
    presupuestos = await servicio._presupuestos(session, pedido.id)
    precios = await servicio._precios(session, [p.id for p in presupuestos])
    return servicio._cuadro(items, presupuestos, precios).total_menor_precio or None


async def consultar(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID
) -> DetalleContratacion:
    pedido = await servicio._pedido(session, id_pedido)
    await servicio._visible(session, alcance, pedido)
    cfg = await servicio.configuracion(session)
    oficina, actua = await expedientes.donde_esta(session, alcance, pedido.expediente_id)
    cotizando = pedido.estado == EstadoPedido.CONFIRMADO
    puede = actua and oficina == cfg.oficina_compras and cotizando
    tipos = await listar_tipos(session)
    elegida, tipo = await _tipo_elegido(session, pedido.id, tipos)
    opciones = _en_fecha(tipos, _hoy())
    items = await servicio._items(session, pedido.id)
    importe = await _importe(session, pedido, items)
    pliegos = await _pliegos(session, pedido.id)
    garantias = await _garantias(session, pedido.id)
    ofertas = await _oferentes(session, pedido)
    regla = tipo.regla if tipo is not None else None

    pendientes: list[str] = []
    if cotizando and elegida is not None and tipo is not None:
        faltan = (
            faltan_garantias(
                ClaseGarantia.OFERTA,
                regla.garantia_oferta_pct,
                ofertas,
                _en_custodia(garantias, ClaseGarantia.OFERTA),
            )
            if regla is not None and regla.garantia_oferta
            else []
        )
        pendientes = observaciones(
            tipo,
            total=importe,
            justificado=_justificado(elegida, tipo),
            presupuestos=await _cantidad(session, pedido.id),
            pliegos=len(pliegos),
            garantias=faltan,
        )

    ganadores = (
        [
            Oferente(t.proveedor_id, t.nombre, t.total)
            for t in (await servicio.adjudicacion(session, pedido.id)).por_proveedor
        ]
        if pedido.estado == EstadoPedido.ADJUDICADO
        else []
    )
    hoy = _hoy()
    avisos = [
        aviso_garantia_vencida(g.proveedor_nombre, ClaseGarantia(g.clase), g.vence_el)
        for g in garantias
        if g.devuelta_el is None and g.vence_el is not None and g.vence_el < hoy
    ]
    if regla is not None and regla.garantia_cumplimiento:
        en_custodia = _en_custodia(garantias, ClaseGarantia.CUMPLIMIENTO)
        # Una que ya se devolvió se había presentado: no falta.
        devueltas = {
            g.proveedor_id
            for g in garantias
            if g.clase == ClaseGarantia.CUMPLIMIENTO and g.devuelta_el is not None
        }
        avisos += faltan_garantias(
            ClaseGarantia.CUMPLIMIENTO,
            regla.garantia_cumplimiento_pct,
            [
                g
                for g in ganadores
                if g.proveedor_id in en_custodia or g.proveedor_id not in devueltas
            ],
            en_custodia,
        )

    repetidos = await _repetidos(session, alcance, pedido, cfg.dias_repetidos)
    juntos = (
        sum((r.importe or Decimal("0.00") for r in repetidos), importe or Decimal("0.00"))
        if repetidos
        else None
    )
    sugerido = sugerir(opciones, importe)
    referencia = tipo or sugerido
    regla_referencia = referencia.regla if referencia is not None else None
    # Los invitados pueden dejar su garantía antes de que se abran los precios.
    invitados = (
        await session.execute(
            select(InvitacionModel.proveedor_id, InvitacionModel.proveedor_nombre)
            .where(InvitacionModel.pedido_id == pedido.id)
            .order_by(InvitacionModel.proveedor_nombre)
        )
    ).tuples()
    con_oferta = {o.proveedor_id for o in ofertas}
    return DetalleContratacion(
        pedido=pedido,
        elegida=elegida,
        tipo=tipo,
        importe=importe,
        sugerido=sugerido,
        control=hay_control(opciones),
        opciones=opciones,
        observaciones=pendientes,
        avisos=avisos,
        repetidos=repetidos,
        dias_repetidos=cfg.dias_repetidos,
        total_repetidos=juntos,
        pasan_juntos=pasa_el_tope(regla_referencia, juntos)
        and not pasa_el_tope(regla_referencia, importe),
        pliegos=pliegos,
        garantias=garantias,
        proveedores={
            ClaseGarantia.OFERTA: ofertas
            + [Oferente(i, n, Decimal("0.00")) for i, n in invitados if i not in con_oferta],
            ClaseGarantia.CUMPLIMIENTO: ganadores,
        },
        puede_elegir=puede,
        puede_quitar_pliego=puede and await session.get(SolicitudModel, pedido.id) is None,
        puede_garantias=cfg.oficina_compras in alcance.oficinas
        and pedido.estado != EstadoPedido.BORRADOR,
    )


async def _tomar(session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID) -> PedidoModel:
    pedido = await servicio._pedido(session, id_pedido, para_actualizar=True)
    await servicio._tomar_para_compras(session, alcance, pedido)
    return pedido


async def elegir_tipo(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    id_forma: uuid.UUID,
    motivo: str,
) -> None:
    pedido = await _tomar(session, alcance, id_pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="cambiar el tipo de contratación")
    opciones = _en_fecha(await listar_tipos(session), _hoy())
    tipo = next((t for t in opciones if t.id == id_forma), None)
    if tipo is None:
        raise CompraInvalida("Elegí un tipo de contratación de la lista.")
    importe = await _importe(session, pedido, await servicio._items(session, pedido.id))
    sugerido = sugerir(opciones, importe)
    distinto = (sugerido is not None and sugerido.id != tipo.id) or pasa_el_tope(
        tipo.regla, importe
    )
    if tipo.regla is not None and tipo.regla.impide_adjudicar and pasa_el_tope(tipo.regla, importe):
        assert importe is not None and tipo.regla.tope is not None  # lo controla pasa_el_tope
        raise CompraInvalida(
            f"{formatear_pesos(importe)} pasa el tope de «{tipo.nombre}» "
            f"({formatear_pesos(tipo.regla.tope)}). Elegí otro tipo."
        )
    if distinto:
        assert importe is not None  # sin importe no se sugiere ni se controla
        que = (
            f"por qué no es «{sugerido.nombre}», el que corresponde por {formatear_pesos(importe)}"
            if sugerido is not None
            else f"por qué se elige, si {formatear_pesos(importe)} pasa su tope"
        )
        motivo = validar_motivo(motivo, que)
    else:
        motivo = ""
    fila = await session.get(ContratacionModel, pedido.id, populate_existing=True)
    antes = str(fila.forma_id) if fila is not None else None
    if fila is None:
        fila = ContratacionModel(pedido_id=pedido.id)
        session.add(fila)
    fila.forma_id, fila.sugerida_id = tipo.id, sugerido.id if sugerido is not None else None
    fila.importe, fila.fecha = importe, _hoy()
    fila.motivo, fila.motivo_adjudicacion = motivo, ""
    fila.elegida_en, fila.elegida_por = ahora_utc(), servicio._firma(alcance.actor)
    pedido.actualizado_en = ahora_utc()
    servicio._evento(
        session,
        alcance.actor,
        "compras.pedido.tipo",
        "pedido",
        str(pedido.id),
        {
            "antes": antes,
            "tipo": str(tipo.id),
            "sugerido": str(fila.sugerida_id) if fila.sugerida_id else None,
            "importe": str(importe) if importe is not None else None,
            "motivo": motivo,
        },
    )
    await session.commit()


async def controlar_adjudicacion(
    session: AsyncSession,
    alcance: Alcance,
    pedido: PedidoModel,
    *,
    total: Decimal,
    ganadores: set[uuid.UUID],
    motivo: str,
) -> str:
    """Controla lo que pide el tipo y devuelve lo que se agrega a la actuación. Quien llama
    confirma la transacción."""
    tipos = await listar_tipos(session)
    elegida, tipo = await _tipo_elegido(session, pedido.id, tipos)
    lineas: list[str] = []
    if elegida is None or tipo is None:
        if hay_control(_en_fecha(tipos, _hoy())):
            raise CompraInvalida("Elegí el tipo de contratación antes de adjudicar.")
    else:
        garantias = await _garantias(session, pedido.id)
        en_custodia = _en_custodia(garantias, ClaseGarantia.OFERTA)
        ofertas = await _oferentes(session, pedido)
        regla = tipo.regla
        faltan = (
            faltan_garantias(
                ClaseGarantia.OFERTA,
                regla.garantia_oferta_pct,
                [o for o in ofertas if o.proveedor_id in ganadores],
                en_custodia,
            )
            if regla is not None and regla.garantia_oferta
            else []
        )
        pendientes = observaciones(
            tipo,
            total=total,
            justificado=_justificado(elegida, tipo),
            presupuestos=await _cantidad(session, pedido.id),
            pliegos=len(await _pliegos(session, pedido.id)),
            garantias=faltan,
        )
        lineas.append(f"Tipo de contratación: {tipo.nombre}.")
        if regla is not None and regla.norma:
            lineas.append(f"Norma: {regla.norma}.")
        if elegida.motivo:
            lineas.append(f"Motivo del tipo elegido: {elegida.motivo}")
        elegida.motivo_adjudicacion = ""
        if pendientes:
            if regla is not None and regla.impide_adjudicar:
                raise CompraInvalida(
                    f"{' '.join(pendientes)} Este tipo no deja adjudicar hasta que se cumpla."
                )
            if not motivo.strip():
                raise CompraInvalida(
                    f"{' '.join(pendientes)} Para adjudicar igual, escribí el motivo."
                )
            elegida.motivo_adjudicacion = validar_motivo(motivo)
            lineas.append(" ".join(pendientes))
            lineas.append(f"Motivo para adjudicar igual: {elegida.motivo_adjudicacion}")
        if en_custodia:
            nombres = {o.proveedor_id: o.nombre for o in ofertas}
            lineas.append(
                "Garantías de oferta: "
                + "; ".join(
                    f"{nombres[p]}, {formatear_pesos(v)}"
                    for p, v in en_custodia.items()
                    if p in nombres
                )
                + "."
            )
    cfg = await servicio.configuracion(session)
    # Un expediente reservado no se nombra en otro.
    repetidos = [
        r for r in await _repetidos(session, alcance, pedido, cfg.dias_repetidos) if not r.reservado
    ]
    if repetidos:
        numeros = ", ".join(f"{r.pedido.numero}/{r.pedido.anio}" for r in repetidos)
        lineas.append(
            f"Aviso: la misma oficina pidió algo similar en {cfg.dias_repetidos} días "
            f"(pedido n.º {numeros})."
        )
    return "\n".join(lineas)


async def exigir_misma_forma(
    session: AsyncSession, id_pedido: uuid.UUID, id_forma: uuid.UUID
) -> bool:
    """Para la imputación preventiva: si Compras eligió el tipo, va ese. Devuelve si lo eligió."""
    elegida = await session.get(ContratacionModel, id_pedido)
    if elegida is None:
        return False
    if elegida.forma_id != id_forma:
        forma = await session.get(FormaContratacionModel, elegida.forma_id)
        assert forma is not None  # clave foránea
        raise CompraInvalida(
            f"Compras eligió «{forma.nombre}» para esta compra. Si no corresponde, devolvele el "
            "expediente para que reabra el cuadro y lo cambie."
        )
    return True


# --- Pliego ------------------------------------------------------------------------------------


async def agregar_pliego(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    descripcion: str,
    archivo: ArchivoRecibido,
) -> PliegoModel:
    pedido = await servicio._pedido(session, id_pedido, para_actualizar=True)
    exp = await servicio._tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="agregar el pliego")
    que = texto(descripcion)
    if not 3 <= len(que) <= LARGO_DESCRIPCION_PLIEGO:
        raise CompraInvalida(
            f"Escribí qué es el archivo (de 3 a {LARGO_DESCRIPCION_PLIEGO} caracteres)."
        )
    if len(await _pliegos(session, pedido.id)) >= MAX_PLIEGOS:
        raise CompraInvalida(f"Se pueden cargar hasta {MAX_PLIEGOS} archivos de pliego.")
    leido = servicio._leer_archivo(archivo, "Pliego")
    assert leido is not None  # el archivo es obligatorio
    fila = PliegoModel(
        id=uuid.uuid7(),
        pedido_id=pedido.id,
        descripcion=que,
        nombre=leido.nombre_archivo,
        tipo=leido.tipo,
        tamano=len(leido.contenido),
        sha256=hashlib.sha256(leido.contenido).hexdigest(),
        contenido=leido.contenido,
        subido_en=ahora_utc(),
        subido_por=servicio._firma(alcance.actor),
    )
    session.add(fila)
    pedido.actualizado_en = ahora_utc()
    expedientes.anotar(  # constancia sin foja
        session,
        alcance,
        exp,
        f"Se cargó el pliego del pedido n.º {pedido.numero}/{pedido.anio}: {que} "
        f"({leido.nombre_archivo}). Huella SHA-256: {fila.sha256}",
        0,
    )
    servicio._evento(
        session,
        alcance.actor,
        "compras.pliego.alta",
        "pedido",
        str(pedido.id),
        {"pliego": str(fila.id), "descripcion": que, "sha256": fila.sha256},
    )
    await session.commit()
    return fila


async def _pliego(session: AsyncSession, id_pedido: uuid.UUID, id_pliego: uuid.UUID) -> PliegoModel:
    fila = await session.get(PliegoModel, id_pliego)
    if fila is None or fila.pedido_id != id_pedido:
        raise NoExiste("Ese archivo no está en el pliego del pedido.")
    return fila


async def quitar_pliego(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_pliego: uuid.UUID
) -> None:
    """Solo antes de pedir precios: después los proveedores ya pudieron leerlo."""
    pedido = await servicio._pedido(session, id_pedido, para_actualizar=True)
    exp = await servicio._tomar_para_compras(session, alcance, pedido)
    exigir_estado(pedido.estado, EstadoPedido.CONFIRMADO, accion="quitar el pliego")
    fila = await _pliego(session, pedido.id, id_pliego)
    if await session.get(SolicitudModel, pedido.id) is not None:
        raise CompraInvalida(
            "Ya se pidieron precios con este pliego. Si cambia algo, agregá una aclaración."
        )
    await session.delete(fila)
    pedido.actualizado_en = ahora_utc()
    expedientes.anotar(
        session,
        alcance,
        exp,
        f"Se quitó del pliego del pedido n.º {pedido.numero}/{pedido.anio}: {fila.descripcion} "
        f"({fila.nombre}). Huella SHA-256: {fila.sha256}",
        0,
    )
    servicio._evento(
        session,
        alcance.actor,
        "compras.pliego.quitado",
        "pedido",
        str(pedido.id),
        {"pliego": str(fila.id), "descripcion": fila.descripcion, "sha256": fila.sha256},
    )
    await session.commit()


async def archivo_pliego(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_pliego: uuid.UUID
) -> PliegoModel:
    pedido = await servicio._pedido(session, id_pedido)
    await servicio._visible(session, alcance, pedido)
    fila = await _pliego(session, pedido.id, id_pliego)
    await session.refresh(fila, ["contenido"])
    return fila


async def exigir_pliego(session: AsyncSession, id_pedido: uuid.UUID) -> None:
    """Antes del primer pedido de precios: si el tipo lleva pliego, tiene que estar."""
    _, tipo = await _tipo_elegido(session, id_pedido, await listar_tipos(session))
    if tipo is None or tipo.regla is None or not tipo.regla.lleva_pliego:
        return
    if not await _pliegos(session, id_pedido):
        raise CompraInvalida(f"«{tipo.nombre}» lleva pliego: cargalo antes de pedir precios.")


# --- Garantías ---------------------------------------------------------------------------------


async def _tomar_garantias(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID
) -> PedidoModel:
    pedido = await servicio._pedido(session, id_pedido, para_actualizar=True)
    await servicio._visible(session, alcance, pedido)
    if (await servicio.configuracion(session)).oficina_compras not in alcance.oficinas:
        raise SinPermisoCompras("Las garantías las registra Compras.")
    return pedido


async def recibir_garantia(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    clase: str,
    id_proveedor: uuid.UUID,
    instrumento: str,
    importe: str,
    recibida_el: date,
    vence_el: date | None,
) -> GarantiaModel:
    pedido = await _tomar_garantias(session, alcance, id_pedido)
    exigir_estado(
        pedido.estado,
        EstadoPedido.CONFIRMADO,
        EstadoPedido.ADJUDICADO,
        accion="registrar una garantía",
    )
    try:
        que = ClaseGarantia(clase)
    except ValueError as exc:
        raise CompraInvalida("Elegí si la garantía es de oferta o de cumplimiento.") from exc
    detalle = await consultar(session, alcance, pedido.id)
    proveedor = next((o for o in detalle.proveedores[que] if o.proveedor_id == id_proveedor), None)
    if proveedor is None:
        raise CompraInvalida(
            "La garantía de oferta es de un proveedor invitado o que cotizó."
            if que == ClaseGarantia.OFERTA
            else "La garantía de cumplimiento es de un proveedor adjudicado."
        )
    papel = texto(instrumento)
    if not 3 <= len(papel) <= LARGO_INSTRUMENTO:
        raise CompraInvalida("Escribí qué dejó el proveedor (por ejemplo, el n.º de la póliza).")
    valor = leer_importe(importe, "el importe de la garantía")
    if valor is None:
        raise CompraInvalida("Escribí el importe de la garantía.")
    if recibida_el > _hoy():
        raise CompraInvalida("La fecha en que se recibió no puede ser posterior a hoy.")
    if vence_el is not None and vence_el < recibida_el:
        raise CompraInvalida("El vencimiento no puede ser anterior a la fecha en que se recibió.")
    fila = GarantiaModel(
        id=uuid.uuid7(),
        pedido_id=pedido.id,
        proveedor_id=proveedor.proveedor_id,
        proveedor_nombre=proveedor.nombre,
        clase=que.value,
        instrumento=papel,
        importe=valor,
        recibida_el=recibida_el,
        vence_el=vence_el,
        creada_en=ahora_utc(),
        creada_por=servicio._firma(alcance.actor),
    )
    session.add(fila)
    servicio._evento(
        session,
        alcance.actor,
        "compras.garantia.recibida",
        "pedido",
        str(pedido.id),
        {
            "garantia": str(fila.id),
            "clase": que.value,
            "proveedor_id": str(proveedor.proveedor_id),
            "importe": str(valor),
        },
    )
    await session.commit()
    return fila


async def _garantia(
    session: AsyncSession, pedido: PedidoModel, id_garantia: uuid.UUID
) -> GarantiaModel:
    fila = await session.get(GarantiaModel, id_garantia, populate_existing=True)
    if fila is None or fila.pedido_id != pedido.id:
        raise NoExiste("Esa garantía no es de este pedido.")
    if fila.devuelta_el is not None:
        raise CompraInvalida(f"Esa garantía ya se devolvió el {formatear_fecha(fila.devuelta_el)}.")
    return fila


async def devolver_garantia(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    id_garantia: uuid.UUID,
    *,
    fecha: date,
) -> None:
    pedido = await _tomar_garantias(session, alcance, id_pedido)
    fila = await _garantia(session, pedido, id_garantia)
    if not fila.recibida_el <= fecha <= _hoy():
        raise CompraInvalida("La devolución va entre el día en que se recibió y hoy.")
    fila.devuelta_el, fila.devuelta_por = fecha, servicio._firma(alcance.actor)
    servicio._evento(
        session,
        alcance.actor,
        "compras.garantia.devuelta",
        "pedido",
        str(pedido.id),
        {"garantia": str(fila.id), "fecha": fecha.isoformat()},
    )
    await session.commit()


async def quitar_garantia(
    session: AsyncSession, alcance: Alcance, id_pedido: uuid.UUID, id_garantia: uuid.UUID
) -> None:
    """Para corregir una carga equivocada. Lo que decía queda en la auditoría."""
    pedido = await _tomar_garantias(session, alcance, id_pedido)
    fila = await _garantia(session, pedido, id_garantia)
    servicio._evento(
        session,
        alcance.actor,
        "compras.garantia.quitada",
        "pedido",
        str(pedido.id),
        {
            "garantia": str(fila.id),
            "clase": fila.clase,
            "proveedor_id": str(fila.proveedor_id),
            "instrumento": fila.instrumento,
            "importe": str(fila.importe),
            "recibida_el": fila.recibida_el.isoformat(),
        },
    )
    await session.delete(fila)
    await session.commit()
