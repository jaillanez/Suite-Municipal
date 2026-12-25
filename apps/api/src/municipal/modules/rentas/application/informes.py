"""Informes del sistema actual de Rentas: subirlos, borrarlos y consultar lo que traen.

Es una copia a una fecha, solo para consultar: no es el padrón ni la deuda de 1908, y ni la caja ni
las liquidaciones la usan.

Quién: Rentas y los administradores suben y borran; también consultan las oficinas de consulta. Las
oficinas que solo liquidan sus rubros no entran. El registro de eventos no lleva datos personales.

Si un inmueble o un plan está en varios informes, vale el del informe con la fecha más nueva.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, fields
from datetime import date

from sqlalchemy import ColumnElement, Select, and_, delete, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

from municipal.modules.bancos.domain.planilla import leer_planilla
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.rentas.application.servicio import (
    Acceso,
    NoExiste,
    Repetido,
    SinPermisoRentas,
    _exigir_opera,
    acceso,
)
from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.informes import Informe, TipoInforme, leer_informe
from municipal.modules.rentas.domain.liquidacion import dni_de
from municipal.modules.rentas.infrastructure.models import (
    ContribuyenteInmuebleModel,
    ContribuyenteModel,
    InformeCuotaModel,
    InformeInmuebleModel,
    InformeModel,
    InformePlanModel,
    InmuebleModel,
)
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

MAXIMO_RESULTADOS = 50
POR_PAGINA = 50


@dataclass(frozen=True, slots=True)
class Encontrado:
    nomenclatura: str
    titular: str
    domicilio: str
    planes: int
    impagas: int  # cuotas impagas de todos sus planes
    con_cuenta: bool  # se subió su cuenta corriente: se ven las cuotas


@dataclass(frozen=True, slots=True)
class InmuebleFechado:
    inmueble: InformeInmuebleModel
    fecha: date


@dataclass(frozen=True, slots=True)
class PlanFechado:
    plan: InformePlanModel
    fecha: date


@dataclass(frozen=True, slots=True)
class Ficha:
    nomenclatura: str
    inmueble: InmuebleFechado | None
    planes: list[PlanFechado]
    cuotas: list[InformeCuotaModel]
    cuenta_al: date | None


@dataclass(frozen=True, slots=True)
class Resumen:
    inmuebles: int
    cuentas: int  # inmuebles con su cuenta corriente
    planes: int
    planes_con_impagas: int


async def _exigir_ve_todas(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.ve_todas:
        raise SinPermisoRentas(
            "Los contribuyentes los consultan Rentas y sus oficinas de consulta."
        )
    return a


async def _exigir_ve_registro(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.ve_registro:
        raise SinPermisoRentas(
            "Los contribuyentes los consultan Rentas, sus oficinas de consulta y Comercio."
        )
    return a


# --- Subir y borrar ----------------------------------------------------------------------------


def _leer(archivo: bytes) -> tuple[Informe, str]:
    """El informe y su huella, que sale de las celdas: vale aunque se vuelva a guardar el Excel."""
    try:
        filas = leer_planilla(archivo)
        huella = hashlib.sha256(json.dumps(filas, ensure_ascii=False).encode()).hexdigest()
        return leer_informe(filas), huella
    except BancoInvalido as exc:  # la lectura del Excel es la misma que la de los bancos
        raise RentasInvalida(str(exc)) from exc


async def _que_no_este(session: AsyncSession, huella: str) -> None:
    subido = await session.scalar(select(InformeModel).where(InformeModel.huella == huella))
    if subido is not None:
        dia = formatear_fecha(subido.fecha)
        raise Repetido(f"Ese archivo ya está subido, con fecha {dia}.")


async def revisar(session: AsyncSession, alcance: Alcance, archivo: bytes) -> Informe:
    """Qué trae el archivo, sin guardar nada."""
    await _exigir_opera(session, alcance)
    informe, huella = _leer(archivo)
    await _que_no_este(session, huella)
    return informe


def _columnas(renglon: object) -> dict[str, object]:
    return {c.name: getattr(renglon, c.name) for c in fields(renglon)}  # type: ignore[arg-type]


async def subir(
    session: AsyncSession, alcance: Alcance, archivo: bytes, fecha: date
) -> InformeModel:
    await _exigir_opera(session, alcance)
    if fecha > _hoy():
        raise RentasInvalida("La fecha del informe no puede ser posterior a hoy.")
    x, huella = _leer(archivo)
    if x.fecha is not None and x.fecha != fecha:
        raise RentasInvalida(f"El archivo dice que es del {formatear_fecha(x.fecha)}.")
    await _que_no_este(session, huella)
    informe = InformeModel(
        id=uuid.uuid4(),
        tipo=x.tipo.value,
        fecha=fecha,
        detalle=x.detalle[:200],
        huella=huella,
        cantidad=x.cantidad,
        sin_leer=x.sin_leer,
        subido_por=_firma(alcance.actor),
        subido_en=ahora_utc(),
    )
    session.add(informe)
    await session.flush()
    for modelo, renglones in (
        (InformeInmuebleModel, x.inmuebles),
        (InformeCuotaModel, x.cuotas),
        (InformePlanModel, x.planes),
    ):
        session.add_all([modelo(informe_id=informe.id, **_columnas(r)) for r in renglones])
    _evento(
        session,
        alcance.actor,
        "rentas.informe_subido",
        "informe",
        str(informe.id),
        {"tipo": informe.tipo, "fecha": fecha.isoformat(), "renglones": informe.cantidad},
    )
    await session.commit()
    return informe


async def borrar(session: AsyncSession, alcance: Alcance, id_informe: uuid.UUID) -> None:
    await _exigir_opera(session, alcance)
    informe = await session.get(InformeModel, id_informe)
    if informe is None:
        raise NoExiste("Ese informe no existe o ya se borró.")
    datos = {
        "tipo": informe.tipo,
        "fecha": informe.fecha.isoformat(),
        "renglones": informe.cantidad,
    }
    # Lo que trajo se va con él (ON DELETE CASCADE).
    await session.execute(delete(InformeModel).where(InformeModel.id == id_informe))
    _evento(session, alcance.actor, "rentas.informe_borrado", "informe", str(id_informe), datos)
    await session.commit()


async def listar(session: AsyncSession, alcance: Alcance) -> list[InformeModel]:
    await _exigir_ve_todas(session, alcance)
    filas = await session.scalars(
        select(InformeModel).order_by(InformeModel.fecha.desc(), InformeModel.subido_en.desc())
    )
    return list(filas.all())


# --- Consultar ---------------------------------------------------------------------------------


def _inmuebles_al_dia() -> Select[tuple[InformeInmuebleModel, date]]:
    return (
        select(InformeInmuebleModel, InformeModel.fecha)
        .join(InformeModel, InformeModel.id == InformeInmuebleModel.informe_id)
        .distinct(InformeInmuebleModel.nomenclatura)
        .order_by(
            InformeInmuebleModel.nomenclatura,
            InformeModel.fecha.desc(),
            # A igual fecha, el padrón trae más datos que la cuenta corriente.
            (InformeModel.tipo == TipoInforme.PADRON.value).desc(),
            InformeModel.subido_en.desc(),
        )
    )


def _planes_al_dia() -> Select[tuple[InformePlanModel, date]]:
    return (
        select(InformePlanModel, InformeModel.fecha)
        .join(InformeModel, InformeModel.id == InformePlanModel.informe_id)
        .distinct(InformePlanModel.numero)
        .order_by(InformePlanModel.numero, InformeModel.fecha.desc(), InformeModel.subido_en.desc())
    )


def _con_cuenta() -> Select[tuple[str]]:
    """Las nomenclaturas que tienen subida su cuenta corriente."""
    return (
        select(InformeInmuebleModel.nomenclatura)
        .join(InformeModel, InformeModel.id == InformeInmuebleModel.informe_id)
        .where(InformeModel.tipo == TipoInforme.CUENTA.value)
        .distinct()
    )


async def resumen(session: AsyncSession, alcance: Alcance) -> Resumen:
    await _exigir_ve_todas(session, alcance)
    planes = _planes_al_dia().subquery()
    inmuebles = select(InformeInmuebleModel.nomenclatura).union(
        select(InformePlanModel.nomenclatura), select(InmuebleModel.nomenclatura)
    )
    return Resumen(
        await session.scalar(select(func.count()).select_from(inmuebles.subquery())) or 0,
        await session.scalar(select(func.count()).select_from(_con_cuenta().subquery())) or 0,
        await session.scalar(select(func.count()).select_from(planes)) or 0,
        await session.scalar(select(func.count()).select_from(planes).where(planes.c.impagas > 0))
        or 0,
    )


def _con_todas(
    columna: ColumnElement[str] | InstrumentedAttribute[str], palabras: Sequence[str]
) -> ColumnElement[bool]:
    return and_(true(), *(columna.icontains(p, autoescape=True) for p in palabras))


async def buscar(
    session: AsyncSession, alcance: Alcance, texto: str, *, solo_con_cuenta: bool = False
) -> tuple[list[Encontrado], bool]:
    """Por nomenclatura, nombre, domicilio o DNI; vacío, los primeros por nombre.

    ``solo_con_cuenta``: solo los que tienen subida su cuenta corriente. Quien no ve la deuda
    encuentra los inmuebles, sin sus planes ni si tienen cuenta.
    """
    a = await _exigir_ve_registro(session, alcance)
    if solo_con_cuenta and not a.ve_deuda:
        raise SinPermisoRentas("Tu oficina no ve la deuda de los contribuyentes.")
    palabras = texto.split()
    digitos = "".join(ch for ch in texto if ch not in " .-/")
    es_numero = digitos.isascii() and digitos.isdigit()
    sub_i = _inmuebles_al_dia().subquery()
    sub_p = _planes_al_dia().subquery()
    i, p = aliased(InformeInmuebleModel, sub_i), aliased(InformePlanModel, sub_p)
    en_inmueble = or_(
        _con_todas(sub_i.c.titular, palabras), _con_todas(sub_i.c.domicilio, palabras)
    )
    en_plan = or_(
        _con_todas(sub_p.c.titular, palabras),
        _con_todas(sub_p.c.suscriptor, palabras),
        _con_todas(sub_p.c.domicilio, palabras),
    )
    if es_numero:
        documentos = {digitos}
        if dni := dni_de(digitos):
            documentos |= {dni, dni.removeprefix("0")}
        en_inmueble = or_(en_inmueble, sub_i.c.nomenclatura == digitos)
        en_plan = or_(en_plan, sub_p.c.nomenclatura == digitos, sub_p.c.documento.in_(documentos))
    if solo_con_cuenta:
        en_inmueble = and_(en_inmueble, sub_i.c.nomenclatura.in_(_con_cuenta()))
        en_plan = and_(en_plan, sub_p.c.nomenclatura.in_(_con_cuenta()))
    tope = MAXIMO_RESULTADOS + 1
    hallados: dict[str, tuple[str, str]] = {}
    for x in await session.scalars(
        select(p).where(en_plan).order_by(sub_p.c.titular, sub_p.c.nomenclatura).limit(tope)
    ):
        hallados[x.nomenclatura] = (x.titular, x.domicilio)
    for y in await session.scalars(
        select(i).where(en_inmueble).order_by(sub_i.c.titular, sub_i.c.nomenclatura).limit(tope)
    ):
        hallados[y.nomenclatura] = (y.titular, y.domicilio)
    if not solo_con_cuenta:
        for nom, titular, domicilio in await _cargados(session, palabras, digitos, tope):
            hallados[nom] = (hallados.get(nom, ("", ""))[0] or titular, domicilio)
    ordenados = sorted(hallados.items(), key=lambda x: (x[1][0], x[0]))
    mostrados = ordenados[:MAXIMO_RESULTADOS]
    hay_mas = len(ordenados) > MAXIMO_RESULTADOS
    if not a.ve_deuda:
        return [Encontrado(n, t, d, 0, 0, False) for n, (t, d) in mostrados], hay_mas
    con_cuenta = set(
        await session.scalars(
            _con_cuenta().where(InformeInmuebleModel.nomenclatura.in_([n for n, _ in mostrados]))
        )
    )
    de_planes = {
        nom: (n, impagas)
        for nom, n, impagas in await session.execute(
            select(sub_p.c.nomenclatura, func.count(), func.sum(sub_p.c.impagas))
            .where(sub_p.c.nomenclatura.in_([n for n, _ in mostrados]))
            .group_by(sub_p.c.nomenclatura)
        )
    }
    return [
        Encontrado(nom, titular, domicilio, *de_planes.get(nom, (0, 0)), nom in con_cuenta)
        for nom, (titular, domicilio) in mostrados
    ], hay_mas


async def _cargados(
    session: AsyncSession, palabras: Sequence[str], digitos: str, tope: int
) -> Sequence[tuple[str, str, str]]:
    """Los que cargó Rentas a mano, con el nombre de un titular confirmado."""
    m, c, de = InmuebleModel, ContribuyenteModel, ContribuyenteInmuebleModel
    filas = await session.execute(
        select(m.nomenclatura, func.coalesce(func.min(c.nombre), ""), m.domicilio)
        .outerjoin(de, de.nomenclatura == m.nomenclatura)
        .outerjoin(c, c.id == de.contribuyente_id)
        .where(
            or_(
                _con_todas(m.domicilio, palabras),
                _con_todas(c.nombre, palabras),
                m.nomenclatura == digitos,
                c.documento == digitos,
                and_(c.cuit != "", c.cuit == digitos),
            )
        )
        .group_by(m.nomenclatura)
        .order_by(m.nomenclatura)
        .limit(tope)
    )
    return filas.tuples().all()


async def ficha(session: AsyncSession, alcance: Alcance, nomenclatura: str) -> Ficha:
    a = await _exigir_ve_registro(session, alcance)
    inmueble = (
        await session.execute(
            _inmuebles_al_dia().where(InformeInmuebleModel.nomenclatura == nomenclatura)
        )
    ).first()
    planes = await session.execute(
        _planes_al_dia().where(InformePlanModel.nomenclatura == nomenclatura)
    )
    lista = [PlanFechado(p, f) for p, f in planes]
    cuenta = (
        await session.execute(
            select(InformeModel.id, InformeModel.fecha)
            .join(InformeInmuebleModel, InformeInmuebleModel.informe_id == InformeModel.id)
            .where(
                InformeModel.tipo == TipoInforme.CUENTA.value,
                InformeInmuebleModel.nomenclatura == nomenclatura,
            )
            .order_by(InformeModel.fecha.desc(), InformeModel.subido_en.desc())
            .limit(1)
        )
    ).first()
    if inmueble is None and not lista and await session.get(InmuebleModel, nomenclatura) is None:
        raise NoExiste("Esa nomenclatura no está cargada ni en los informes subidos.")
    if not a.ve_deuda:
        lista, cuenta = [], None
    cuotas: list[InformeCuotaModel] = []
    if cuenta is not None:
        filas = await session.scalars(
            select(InformeCuotaModel)
            .where(InformeCuotaModel.informe_id == cuenta[0])
            .order_by(InformeCuotaModel.anio.desc(), InformeCuotaModel.cuota.desc())
        )
        cuotas = list(filas.all())
    return Ficha(
        nomenclatura,
        None if inmueble is None else InmuebleFechado(inmueble[0], inmueble[1]),
        sorted(lista, key=lambda x: -x.plan.numero),
        cuotas,
        None if cuenta is None else cuenta[1],
    )


async def listar_planes(
    session: AsyncSession, alcance: Alcance, *, solo_impagas: bool, pagina: int
) -> tuple[list[PlanFechado], int]:
    await _exigir_ve_todas(session, alcance)
    sub = _planes_al_dia().subquery()
    p = aliased(InformePlanModel, sub)
    filtro = [sub.c.impagas > 0] if solo_impagas else []
    total = await session.scalar(select(func.count()).select_from(sub).where(*filtro))
    filas = await session.execute(
        select(p, sub.c.fecha)
        .where(*filtro)
        .order_by(sub.c.impagas.desc(), sub.c.titular, sub.c.numero)
        .limit(POR_PAGINA)
        .offset((pagina - 1) * POR_PAGINA)
    )
    return [PlanFechado(x, f) for x, f in filas], int(total or 0)
