"""Diferencias para revisar: lo que quedó sin explicar al conciliar los cobros de un canal.

La lista sale de las propias conciliaciones (también de las hechas antes de que existiera). Revisar
una diferencia crea otra conciliación que la compensa, así el resultado del período sigue cerrando:

- conciliarla con renglones del banco o movimientos del libro que estaban sueltos;
- cruzarla con diferencias del signo contrario;
- pasarla al libro como movimiento: una sola por todas, o una por cada una.

Lo que no se llega a explicar queda en la lista como resto. Todo se puede deshacer mientras el
período siga abierto.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro
from municipal.modules.bancos.application.conciliacion import (
    COMISIONES_DEL_MES,
    _movimientos_libres,
    _renglones_sueltos,
    _signo,
)
from municipal.modules.bancos.application.servicio import (
    CERO,
    NoExiste,
    _bloquear_cuenta,
    _exigir_fecha,
    _libro,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.diferencias import (
    ClaseDiferencia,
    Revision,
    leer_nota,
    resto_al_conciliar,
    resto_al_cruzar,
    tipo_en_el_libro,
)
from municipal.modules.bancos.domain.especies import Especie
from municipal.modules.bancos.domain.libro_anterior import es_comision_bancaria
from municipal.modules.bancos.domain.recaudacion import Acredita
from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    Origen,
    Sentido,
    Tipo,
    _normalizar,
    validar_concepto,
)
from municipal.modules.bancos.infrastructure.models import (
    CanalModel,
    ExtractoModel,
    GrupoModel,
    LibroModel,
    MovimientoModel,
    RenglonModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

MAXIMO_CANDIDATOS = 40
SIN_EMPRESA = "Otros cobros"
MAXIMO_MARCADAS = 500


@dataclass(frozen=True, slots=True)
class Item:
    """Un renglón del banco o un movimiento del libro, con signo."""

    id: uuid.UUID
    fecha: date
    concepto: str
    comprobante: str
    importe: Decimal


@dataclass(frozen=True, slots=True)
class Diferencia:
    grupo: GrupoModel
    extracto: ExtractoModel
    cuenta: CuentaModel
    canal: str
    clase: ClaseDiferencia
    importe: Decimal  # libro − banco
    fecha: date
    banco: list[Item]
    libro: list[Item]
    puede_ser_comision: bool


@dataclass(frozen=True, slots=True)
class Revisada:
    """Una revisión hecha, con las diferencias que resolvió."""

    grupo: GrupoModel
    extracto: ExtractoModel
    cuenta: CuentaModel
    total: Decimal
    diferencias: list[Diferencia]
    banco: list[Item]
    libro: list[Item]
    deshacible: bool


@dataclass(frozen=True, slots=True)
class Lista:
    pendientes: list[Diferencia]
    revisadas: list[Revisada]
    cuentas: list[CuentaModel]  # las que tienen diferencias, para filtrar
    canales: list[str]
    opera: bool


@dataclass(frozen=True, slots=True)
class Candidato:
    item: Item
    es_banco: bool
    resto: Decimal  # lo que quedaría sin explicar eligiendo solo este


@dataclass(frozen=True, slots=True)
class Opciones:
    total: Decimal
    candidatos: list[Candidato]
    libro_anterior: bool  # el libro de esos meses viene del sistema anterior
    comisiones_cargadas: list[Item]  # las que ese sistema ya cargó en esos meses


def _valor(g: GrupoModel) -> Decimal:
    """Lo que esa conciliación deja sin explicar."""
    return (g.resto if g.revision is not None else g.diferencia) or CERO


def _clase(g: GrupoModel) -> ClaseDiferencia:
    if g.revision is not None:
        return ClaseDiferencia.RESTO
    if g.especie == Especie.REPETIDO.value:
        return ClaseDiferencia.REPETIDO
    if g.canal_id is None:
        return ClaseDiferencia.COMISIONES_BANCO
    return ClaseDiferencia.COMISION if g.es_comision else ClaseDiferencia.REVISAR


async def _items(
    session: AsyncSession, ids: set[uuid.UUID]
) -> tuple[dict[uuid.UUID, list[Item]], dict[uuid.UUID, list[Item]]]:
    banco: dict[uuid.UUID, list[Item]] = {}
    libro: dict[uuid.UUID, list[Item]] = {}
    for r in await session.scalars(
        select(RenglonModel)
        .where(RenglonModel.grupo_id.in_(ids))
        .order_by(RenglonModel.fecha, RenglonModel.orden)
    ):
        assert r.grupo_id is not None
        banco.setdefault(r.grupo_id, []).append(_del_banco(r))
    for m in await session.scalars(
        select(MovimientoModel)
        .where(MovimientoModel.grupo_id.in_(ids))
        .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
    ):
        assert m.grupo_id is not None
        libro.setdefault(m.grupo_id, []).append(_del_libro(m))
    return banco, libro


def _del_banco(r: RenglonModel) -> Item:
    return Item(r.id, r.fecha, r.concepto, r.comprobante, r.importe)


def _del_libro(m: MovimientoModel) -> Item:
    return Item(m.id, m.fecha, m.concepto, m.comprobante, _signo(m))


async def _diferencias(session: AsyncSession, *filtros: object) -> list[Diferencia]:
    filas = (
        await session.execute(
            select(GrupoModel, ExtractoModel, CuentaModel, CanalModel)
            .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
            .join(CuentaModel, CuentaModel.id == ExtractoModel.cuenta_id)
            .outerjoin(CanalModel, CanalModel.id == GrupoModel.canal_id)
            .where(
                func.coalesce(GrupoModel.resto, GrupoModel.diferencia, 0) != 0,
                # Las partes de un cobro armado se compensan entre períodos: no hay qué revisar.
                or_(
                    GrupoModel.especie.is_(None),
                    GrupoModel.especie == Especie.REPETIDO.value,
                ),
                *filtros,  # type: ignore[arg-type]
            )
        )
    ).all()
    banco, libro = await _items(session, {g.id for g, _, _, _ in filas})
    salida = []
    for g, ext, cuenta, canal in filas:
        b, m = banco.get(g.id, []), libro.get(g.id, [])
        # La fecha del cobro en el libro, como en Comisiones; si no hay, la del banco.
        fecha = max((x.fecha for x in (m or b)), default=ext.hasta)
        clase = _clase(g)
        if canal is not None:
            nombre = canal.nombre
        elif clase == ClaseDiferencia.REPETIDO:
            nombre = SIN_EMPRESA
        else:
            nombre = "Varias" if clase == ClaseDiferencia.RESTO else COMISIONES_DEL_MES
        salida.append(
            Diferencia(
                g,
                ext,
                cuenta,
                nombre,
                clase,
                _valor(g),
                fecha,
                b,
                m,
                clase == ClaseDiferencia.REVISAR
                and canal is not None
                and canal.acredita == Acredita.NETO.value
                and _valor(g) > 0,
            )
        )
    salida.sort(key=lambda x: (x.cuenta.banco, x.cuenta.numero, x.extracto.desde, x.fecha))
    return salida


async def listar(
    session: AsyncSession,
    alcance: Alcance,
    *,
    cuenta: uuid.UUID | None = None,
    canal: str = "",
    clase: str = "",
    desde: date | None = None,
    hasta: date | None = None,
) -> Lista:
    """Las diferencias sin revisar y las revisiones hechas, por cuenta, período y fecha."""
    a = await exigir_ve(session, alcance)
    if clase and clase not in {x.value for x in ClaseDiferencia}:
        raise BancoInvalido("Elegí qué diferencias ver.")
    todas = await _diferencias(session)
    revisiones = {
        g.id: (g, ext, c)
        for g, ext, c in (
            await session.execute(
                select(GrupoModel, ExtractoModel, CuentaModel)
                .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
                .join(CuentaModel, CuentaModel.id == ExtractoModel.cuenta_id)
                .where(GrupoModel.revision.is_not(None))
            )
        ).all()
    }

    def entra(d: Diferencia) -> bool:
        return (
            (cuenta is None or d.cuenta.id == cuenta)
            and (not canal or d.canal == canal)
            and (not clase or d.clase.value == clase)
            and (desde is None or d.fecha >= desde)
            and (hasta is None or d.fecha <= hasta)
        )

    por_revision: dict[uuid.UUID, list[Diferencia]] = {}
    for d in todas:
        if d.grupo.revisado_en_id is not None:
            por_revision.setdefault(d.grupo.revisado_en_id, []).append(d)
    banco, libro = await _items(session, set(revisiones))
    revisadas = [
        Revisada(
            g,
            ext,
            c,
            sum((d.importe for d in por_revision.get(g.id, [])), CERO),
            por_revision.get(g.id, []),
            banco.get(g.id, []),
            libro.get(g.id, []),
            a.opera
            and g.revisado_en_id is None
            and (not ext.cerrado or g.revision == Revision.CRUZADA.value),
        )
        for g, ext, c in revisiones.values()
        if any(entra(d) for d in por_revision.get(g.id, []))
    ]
    revisadas.sort(key=lambda x: x.grupo.conciliado_en, reverse=True)
    return Lista(
        [d for d in todas if d.grupo.revisado_en_id is None and entra(d)],
        revisadas,
        sorted({d.cuenta.id: d.cuenta for d in todas}.values(), key=lambda x: (x.banco, x.numero)),
        sorted({d.canal for d in todas}),
        a.opera,
    )


# --- Revisar -----------------------------------------------------------------------------------


async def _marcadas(
    session: AsyncSession, ids: list[uuid.UUID]
) -> tuple[uuid.UUID, list[Diferencia]]:
    """Las diferencias marcadas, todas sin revisar y de la misma cuenta, que queda bloqueada."""
    unicos = list(dict.fromkeys(ids))
    if not unicos:
        raise BancoInvalido("Marcá al menos una diferencia.")
    if len(unicos) > MAXIMO_MARCADAS:
        raise BancoInvalido(f"Marcá hasta {MAXIMO_MARCADAS} diferencias por vez.")
    cuentas = set(
        await session.scalars(
            select(ExtractoModel.cuenta_id)
            .join(GrupoModel, GrupoModel.extracto_id == ExtractoModel.id)
            .where(GrupoModel.id.in_(unicos))
        )
    )
    if len(cuentas) > 1:
        raise BancoInvalido("Marcá diferencias de una sola cuenta bancaria.")
    if not cuentas:
        raise NoExiste("La diferencia no existe: actualizá la página.")
    (id_cuenta,) = cuentas
    await _bloquear_cuenta(session, id_cuenta)
    await session.execute(
        select(GrupoModel)
        .where(GrupoModel.id.in_(unicos))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    lista = await _diferencias(session, GrupoModel.id.in_(unicos))
    if len(lista) != len(unicos):
        raise NoExiste("Una de las diferencias ya no existe: actualizá la página.")
    if any(d.grupo.revisado_en_id is not None for d in lista):
        raise BancoInvalido("Una de las diferencias ya se revisó: actualizá la página.")
    return id_cuenta, lista


async def _periodo_abierto(
    session: AsyncSession, id_cuenta: uuid.UUID, fecha: date
) -> ExtractoModel:
    ext = await session.scalar(
        select(ExtractoModel)
        .where(
            ExtractoModel.cuenta_id == id_cuenta,
            ExtractoModel.cerrado.is_(False),
            ExtractoModel.desde <= fecha,
            ExtractoModel.hasta >= fecha,
        )
        .with_for_update()
    )
    if ext is None:
        raise BancoInvalido(
            f"El {formatear_fecha(fecha)} no cae en ninguna conciliación abierta de la cuenta: "
            "elegí una fecha de un período en curso o abrí esa conciliación."
        )
    return ext


async def _crear_revision(
    session: AsyncSession,
    alcance: Alcance,
    ext: ExtractoModel,
    revision: Revision,
    marcadas: list[Diferencia],
    renglones: list[RenglonModel],
    movimientos: list[MovimientoModel],
    *,
    resto: Decimal,
    nota: str,
    ahora: datetime,
) -> GrupoModel:
    canales = {d.grupo.canal_id for d in marcadas}
    total = sum((d.importe for d in marcadas), CERO)
    grupo = GrupoModel(
        id=uuid.uuid4(),
        extracto_id=ext.id,
        automatico=False,
        conciliado_por=_firma(alcance.actor),
        conciliado_en=ahora,
        canal_id=next(iter(canales)) if len(canales) == 1 else None,
        diferencia=sum((_signo(m) for m in movimientos), CERO)
        - sum((r.importe for r in renglones), CERO),
        es_comision=False,
        revision=revision.value,
        resto=resto,
        nota=nota,
    )
    session.add(grupo)
    await session.flush()
    for r in renglones:
        r.grupo_id = grupo.id
    for m in movimientos:
        m.grupo_id = grupo.id
    for d in marcadas:
        d.grupo.revisado_en_id = grupo.id
    _evento(
        session,
        alcance.actor,
        "bancos.diferencia.revisada",
        "grupo",
        str(grupo.id),
        {
            "como": revision.value,
            "diferencias": [str(d.grupo.id) for d in marcadas],
            "total": str(total),
            "renglones": [str(r.id) for r in renglones],
            "movimientos": [str(m.id) for m in movimientos],
            "resto": str(resto),
        },
    )
    return grupo


async def candidatos(
    session: AsyncSession, alcance: Alcance, ids: list[uuid.UUID], buscar: str = ""
) -> Opciones:
    """Lo suelto del banco y del libro que puede explicar las marcadas, lo más justo primero, y lo
    que el sistema anterior ya cargó en esos meses (para no pasarlo al libro dos veces)."""
    await exigir_opera(session, alcance)
    id_cuenta, marcadas = await _marcadas(session, ids)
    total = sum((d.importe for d in marcadas), CERO)
    lib = await _libro(session, id_cuenta)
    abiertas = list(
        await session.scalars(
            select(ExtractoModel).where(
                ExtractoModel.cuenta_id == id_cuenta, ExtractoModel.cerrado.is_(False)
            )
        )
    )
    salida: list[Candidato] = []
    if abiertas and total != 0:
        for r in await session.scalars(
            select(RenglonModel).where(
                RenglonModel.extracto_id.in_([e.id for e in abiertas]),
                RenglonModel.grupo_id.is_(None),
            )
        ):
            salida.append(Candidato(_del_banco(r), True, total - r.importe))
        for m in await session.scalars(
            select(MovimientoModel).where(
                MovimientoModel.cuenta_id == id_cuenta,
                MovimientoModel.anulado.is_(False),
                MovimientoModel.grupo_id.is_(None),
                MovimientoModel.fecha >= lib.fecha_inicio,
                or_(*(MovimientoModel.fecha.between(e.desde, e.hasta) for e in abiertas)),
            )
        ):
            salida.append(Candidato(_del_libro(m), False, total + _signo(m)))
    texto = _normalizar(buscar or "")
    salida = [
        c
        for c in salida
        if abs(c.resto) < abs(total)
        and (not texto or texto in _normalizar(f"{c.item.concepto} {c.item.comprobante}"))
    ]
    salida.sort(key=lambda c: (abs(c.resto), c.item.fecha))
    anteriores = await _del_sistema_anterior(session, id_cuenta, {d.fecha for d in marcadas})
    return Opciones(
        total,
        salida[:MAXIMO_CANDIDATOS],
        bool(anteriores),
        [
            _del_libro(m)
            for m in anteriores
            if m.sentido == Sentido.EGRESO.value and es_comision_bancaria(m.concepto)
        ],
    )


async def _del_sistema_anterior(
    session: AsyncSession, id_cuenta: uuid.UUID, fechas: set[date]
) -> list[MovimientoModel]:
    """Los movimientos importados del sistema anterior en los meses de esas fechas."""
    meses = {f"{f:%Y-%m}" for f in fechas}
    return list(
        await session.scalars(
            select(MovimientoModel)
            .where(
                MovimientoModel.cuenta_id == id_cuenta,
                MovimientoModel.anulado.is_(False),
                MovimientoModel.origen == Origen.IMPORTADO.value,
                func.to_char(MovimientoModel.fecha, "YYYY-MM").in_(meses),
            )
            .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
        )
    )


async def conciliar(
    session: AsyncSession,
    alcance: Alcance,
    ids: list[uuid.UUID],
    renglones: list[uuid.UUID],
    movimientos: list[uuid.UUID],
    nota: str = "",
) -> GrupoModel:
    """Concilia las marcadas con lo suelto que se eligió o, si no se eligió nada, entre sí."""
    await exigir_opera(session, alcance)
    id_cuenta, marcadas = await _marcadas(session, ids)
    importes = [d.importe for d in marcadas]
    texto = leer_nota(nota)
    ahora = ahora_utc()
    if not renglones and not movimientos:
        # No mueve nada del banco ni del libro: vale aunque el período esté cerrado.
        ultima = max(marcadas, key=lambda d: d.extracto.hasta)
        grupo = await _crear_revision(
            session,
            alcance,
            ultima.extracto,
            Revision.CRUZADA,
            marcadas,
            [],
            [],
            resto=resto_al_cruzar(importes),
            nota=texto,
            ahora=ahora,
        )
        await session.commit()
        return grupo
    ext, lib = await _donde(session, id_cuenta, renglones, movimientos)
    rs = await _renglones_sueltos(session, ext, renglones)
    ms = await _movimientos_libres(session, ext, lib, movimientos)
    suelto = sum((_signo(m) for m in ms), CERO) - sum((r.importe for r in rs), CERO)
    grupo = await _crear_revision(
        session,
        alcance,
        ext,
        Revision.CONCILIADA,
        marcadas,
        rs,
        ms,
        resto=resto_al_conciliar(importes, suelto),
        nota=texto,
        ahora=ahora,
    )
    await session.commit()
    return grupo


async def _donde(
    session: AsyncSession,
    id_cuenta: uuid.UUID,
    renglones: list[uuid.UUID],
    movimientos: list[uuid.UUID],
) -> tuple[ExtractoModel, LibroModel]:
    """El período en el que queda la revisión: el del renglón del banco o el del movimiento."""
    lib = await _libro(session, id_cuenta)
    if renglones:
        extractos = list(
            await session.scalars(
                select(ExtractoModel)
                .where(
                    ExtractoModel.id.in_(
                        select(RenglonModel.extracto_id).where(RenglonModel.id.in_(renglones))
                    )
                )
                .with_for_update()
            )
        )
        if len(extractos) > 1:
            raise BancoInvalido("Elegí renglones del banco de un solo período.")
        if not extractos or extractos[0].cuenta_id != id_cuenta:
            raise NoExiste("El renglón no existe en esa cuenta.")
        if extractos[0].cerrado:
            raise BancoInvalido("La conciliación de ese renglón ya está cerrada: no se modifica.")
        return extractos[0], lib
    fecha = await session.scalar(
        select(func.max(MovimientoModel.fecha)).where(
            MovimientoModel.id.in_(movimientos), MovimientoModel.cuenta_id == id_cuenta
        )
    )
    if fecha is None:
        raise NoExiste("El movimiento no existe en el libro de esa cuenta.")
    return await _periodo_abierto(session, id_cuenta, fecha), lib


async def pasar_al_libro(
    session: AsyncSession,
    alcance: Alcance,
    ids: list[uuid.UUID],
    *,
    juntas: bool,
    fecha: date | None = None,
    concepto: str = "",
    ya_revisado: bool = False,
) -> list[GrupoModel]:
    """Agrega al libro lo que falta para que coincida con el banco, ya conciliado: un movimiento
    por todas las marcadas o uno por cada una (con su propia fecha, si no se indica otra).

    Si el libro de esos meses viene del sistema anterior, ese puede traerlo cargado: hay que
    confirmar que ya se revisó."""
    await exigir_opera(session, alcance)
    id_cuenta, marcadas = await _marcadas(session, ids)
    texto = validar_concepto(concepto) if (concepto or "").strip() else ""
    lib = await _libro(session, id_cuenta)
    tandas = [marcadas] if juntas else [[d] for d in marcadas]
    planes = []
    for tanda in tandas:
        total = sum((d.importe for d in tanda), CERO)
        comision = all(d.clase == ClaseDiferencia.COMISION for d in tanda) and (
            len({d.grupo.canal_id for d in tanda}) == 1
        )
        cuando = fecha or max(d.fecha for d in tanda)
        planes.append((tanda, total, tipo_en_el_libro(total, comision), cuando))
    fechas = {d.fecha for d in marcadas} | {x[3] for x in planes}
    if not ya_revisado and await _del_sistema_anterior(session, id_cuenta, fechas):
        raise BancoInvalido(
            "El libro de esos meses viene del sistema anterior: revisá que no tenga ya cargado "
            "este importe y confirmalo, para no duplicarlo."
        )
    ahora = ahora_utc()
    firma = _firma(alcance.actor)
    salida = []
    for tanda, total, tipo, cuando in planes:
        await _exigir_fecha(session, lib, cuando)
        ext = await _periodo_abierto(session, id_cuenta, cuando)
        canales = ", ".join(sorted({d.canal for d in tanda}))
        que = "Comisión" if tipo == Tipo.COMISION_RECAUDACION else "Diferencia de conciliación"
        if all(d.clase == ClaseDiferencia.REPETIDO for d in tanda):
            que = "Contrapartida por carga repetida"
        detalle = (
            f"cobro del {formatear_fecha(tanda[0].fecha)}"
            if len(tanda) == 1
            else f"{len(tanda)} cobros del {formatear_fecha(min(d.fecha for d in tanda))} al "
            f"{formatear_fecha(max(d.fecha for d in tanda))}"
        )
        mov = registro.nuevo(
            cuenta_id=id_cuenta,
            fecha=cuando,
            tipo=tipo,
            importe=abs(total),
            concepto=texto or f"{que} · {canales}: {detalle}",
            comprobante="",
            origen=Origen.EXTRACTO,
            firma=firma,
            ahora=ahora,
            canal_id=tanda[0].grupo.canal_id if tipo == Tipo.COMISION_RECAUDACION else None,
        )
        session.add(mov)
        await session.flush()
        salida.append(
            await _crear_revision(
                session,
                alcance,
                ext,
                Revision.LIBRO,
                tanda,
                [],
                [mov],
                resto=CERO,
                nota=texto,
                ahora=ahora,
            )
        )
    await session.commit()
    return salida


async def clasificar(
    session: AsyncSession, alcance: Alcance, ids: list[uuid.UUID], es_comision: bool, nota: str
) -> int:
    """Cambia a dónde va la diferencia: comisión de la empresa o para revisar, y su nota."""
    await exigir_opera(session, alcance)
    _, marcadas = await _marcadas(session, ids)
    texto = leer_nota(nota)
    for d in marcadas:
        if es_comision and not (d.puede_ser_comision or d.clase == ClaseDiferencia.COMISION):
            raise BancoInvalido(
                f"La diferencia de {d.canal} del {formatear_fecha(d.fecha)} no puede ser comisión: "
                "la empresa tiene que descontarla de lo que deposita."
            )
        d.grupo.es_comision = es_comision
        if texto:
            d.grupo.nota = texto
        _evento(
            session,
            alcance.actor,
            "bancos.diferencia.clasificada",
            "grupo",
            str(d.grupo.id),
            {"es_comision": es_comision, "importe": str(d.importe)},
        )
    await session.commit()
    return len(marcadas)


async def deshacer(session: AsyncSession, alcance: Alcance, id_revision: uuid.UUID) -> None:
    """Las diferencias vuelven a la lista, lo elegido queda suelto y lo pasado al libro se anula."""
    await exigir_opera(session, alcance)
    g = await session.get(GrupoModel, id_revision)
    if g is None or g.revision is None:
        raise NoExiste("La revisión no existe.")
    ext = await session.get(ExtractoModel, g.extracto_id)
    assert ext is not None
    await _bloquear_cuenta(session, ext.cuenta_id)
    g = await session.get(GrupoModel, id_revision, with_for_update=True, populate_existing=True)
    ext = await session.get(ExtractoModel, ext.id, with_for_update=True, populate_existing=True)
    if g is None or ext is None:
        raise NoExiste("La revisión ya se deshizo.")
    if ext.cerrado and g.revision != Revision.CRUZADA.value:
        raise BancoInvalido("La conciliación de ese período ya está cerrada: no se modifica.")
    if g.revisado_en_id is not None:
        raise BancoInvalido("Lo que quedó de esta revisión ya se revisó: deshacé primero esa otra.")
    ahora = ahora_utc()
    anulados = []
    for r in await session.scalars(select(RenglonModel).where(RenglonModel.grupo_id == g.id)):
        r.grupo_id = None
    for m in await session.scalars(select(MovimientoModel).where(MovimientoModel.grupo_id == g.id)):
        m.grupo_id = None
        if g.revision == Revision.LIBRO.value:
            m.anulado = True
            m.motivo_anulacion = "Se deshizo la revisión de la diferencia."
            m.anulado_por = _firma(alcance.actor)
            m.anulado_en = ahora
            anulados.append(str(m.id))
    for d in await session.scalars(select(GrupoModel).where(GrupoModel.revisado_en_id == g.id)):
        d.revisado_en_id = None
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.diferencia.revision_deshecha",
        "grupo",
        str(g.id),
        {"como": g.revision, "anulados": anulados},
    )
    await session.delete(g)
    await session.commit()
