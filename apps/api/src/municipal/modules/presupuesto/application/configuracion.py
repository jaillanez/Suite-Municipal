"""Configuración del presupuesto: ejercicios y pauta, responsables, catálogos y compartidas."""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.contabilidad.infrastructure.models import PartidaModel, SectorModel
from municipal.modules.presupuesto.application.comun import (
    Alcance,
    NoExiste,
    Repetido,
    ejercicio_abierto,
    evento,
    exigir_hacienda,
    firma,
    sector_activo,
)
from municipal.modules.presupuesto.domain.reglas import (
    Categoria,
    EstadoEjercicio,
    PresupuestoInvalido,
    texto,
    validar_anio,
    validar_pauta,
)
from municipal.modules.presupuesto.infrastructure.models import (
    CatalogoModel,
    EjercicioModel,
    PartidaSectorModel,
    ResponsableModel,
)
from municipal.shared.domain.tiempo import ahora_utc

# --- Ejercicios -----------------------------------------------------------------------------


async def listar_ejercicios(session: AsyncSession) -> list[EjercicioModel]:
    consulta = select(EjercicioModel).order_by(EjercicioModel.anio.desc())
    return list((await session.execute(consulta)).scalars().all())


async def crear_ejercicio(
    session: AsyncSession, alcance: Alcance, anio: int, pauta: Decimal
) -> EjercicioModel:
    exigir_hacienda(alcance)
    anio = validar_anio(anio)
    pauta = validar_pauta(pauta)
    if await session.get(EjercicioModel, anio) is not None:
        raise Repetido(f"El ejercicio {anio} ya existe.")
    abierto = await session.scalar(
        select(EjercicioModel.anio).where(EjercicioModel.estado == EstadoEjercicio.PREPARACION)
    )
    if abierto is not None:
        raise PresupuestoInvalido(
            f"El anteproyecto {abierto} sigue en preparación. "
            "Cerralo antes de abrir otro ejercicio."
        )
    fila = EjercicioModel(
        anio=anio,
        estado=EstadoEjercicio.PREPARACION,
        pauta_porcentaje=pauta,
        version=0,
        actualizado_en=ahora_utc(),
        actualizado_por=firma(alcance.actor),
    )
    session.add(fila)
    evento(session, alcance.actor, "abrir_ejercicio", "ejercicio", str(anio), {"pauta": str(pauta)})
    await session.commit()
    return fila


async def cambiar_pauta(
    session: AsyncSession, alcance: Alcance, anio: int, pauta: Decimal
) -> EjercicioModel:
    exigir_hacienda(alcance)
    fila = await ejercicio_abierto(session, anio, para_actualizar=True)
    pauta = validar_pauta(pauta)
    if pauta != fila.pauta_porcentaje:
        anterior = fila.pauta_porcentaje
        fila.pauta_porcentaje = pauta
        fila.actualizado_en, fila.actualizado_por = ahora_utc(), firma(alcance.actor)
        evento(
            session,
            alcance.actor,
            "cambiar_pauta",
            "ejercicio",
            str(anio),
            {"anterior": str(anterior), "nueva": str(pauta)},
        )
    await session.commit()
    return fila


# --- Responsables de sector -----------------------------------------------------------------

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(valor: str) -> str:
    email = valor.strip().lower()
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        raise PresupuestoInvalido(
            "Escribí un correo válido (el mismo con el que la persona ingresa)."
        )
    return email


def _nombre(valor: str) -> str:
    nombre = texto(valor)
    if not 3 <= len(nombre) <= 160:
        raise PresupuestoInvalido("El nombre debe tener entre 3 y 160 caracteres.")
    return nombre


async def listar_responsables(session: AsyncSession, alcance: Alcance) -> list[ResponsableModel]:
    exigir_hacienda(alcance)
    consulta = select(ResponsableModel).order_by(
        ResponsableModel.activo.desc(), ResponsableModel.sector_codigo, ResponsableModel.nombre
    )
    return list((await session.execute(consulta)).scalars().all())


async def _email_ocupado(
    session: AsyncSession, email: str, excepto: uuid.UUID | None
) -> str | None:
    consulta = select(ResponsableModel.sector_codigo).where(
        ResponsableModel.email == email, ResponsableModel.activo.is_(True)
    )
    if excepto is not None:
        consulta = consulta.where(ResponsableModel.id != excepto)
    return (await session.execute(consulta)).scalar_one_or_none()


async def crear_responsable(
    session: AsyncSession, alcance: Alcance, email: str, nombre: str, sector: str
) -> ResponsableModel:
    exigir_hacienda(alcance)
    correo, nom = _email(email), _nombre(nombre)
    await sector_activo(session, sector)
    otro = await _email_ocupado(session, correo, None)
    if otro:
        raise Repetido(f"Esa persona ya es responsable del sector {otro}. Modificá ese registro.")
    fila = ResponsableModel(
        id=uuid.uuid7(),
        email=correo,
        nombre=nom,
        sector_codigo=sector,
        activo=True,
        actualizado_en=ahora_utc(),
        actualizado_por=firma(alcance.actor),
    )
    session.add(fila)
    evento(
        session,
        alcance.actor,
        "habilitar_responsable",
        "responsable",
        str(fila.id),
        {"nombre": nom, "sector": sector},
    )
    await session.commit()
    return fila


async def modificar_responsable(
    session: AsyncSession,
    alcance: Alcance,
    id_responsable: uuid.UUID,
    nombre: str,
    sector: str,
    activo: bool,
) -> ResponsableModel:
    exigir_hacienda(alcance)
    fila = await session.get(ResponsableModel, id_responsable, with_for_update=True)
    if fila is None:
        raise NoExiste("El responsable no existe.")
    nom = _nombre(nombre)
    if sector != fila.sector_codigo or (activo and not fila.activo):
        await sector_activo(session, sector)
    if activo and not fila.activo:
        otro = await _email_ocupado(session, fila.email, fila.id)
        if otro:
            raise Repetido(f"Esa persona ya es responsable del sector {otro}.")
    anterior = {"nombre": fila.nombre, "sector": fila.sector_codigo, "activo": fila.activo}
    nuevo = {"nombre": nom, "sector": sector, "activo": activo}
    if anterior != nuevo:
        fila.nombre, fila.sector_codigo, fila.activo = nom, sector, activo
        fila.actualizado_en, fila.actualizado_por = ahora_utc(), firma(alcance.actor)
        evento(
            session,
            alcance.actor,
            "modificar_responsable",
            "responsable",
            str(fila.id),
            {"anterior": anterior, "nuevo": nuevo},
        )
    await session.commit()
    return fila


# --- Catálogos de los formularios -----------------------------------------------------------


async def listar_catalogo(session: AsyncSession) -> list[CatalogoModel]:
    consulta = select(CatalogoModel).order_by(
        CatalogoModel.categoria, CatalogoModel.orden, CatalogoModel.valor
    )
    return list((await session.execute(consulta)).scalars().all())


async def _validar_item(
    session: AsyncSession,
    categoria: Categoria,
    valor: str,
    tipo_padre: str | None,
    multiplicador: Decimal | None,
    excepto: uuid.UUID | None,
) -> tuple[str, str | None, Decimal | None]:
    val = texto(valor)
    if not 2 <= len(val) <= 120:
        raise PresupuestoInvalido("El valor debe tener entre 2 y 120 caracteres.")
    repetido = select(CatalogoModel.id).where(
        CatalogoModel.categoria == categoria, func.lower(CatalogoModel.valor) == val.lower()
    )
    if excepto is not None:
        repetido = repetido.where(CatalogoModel.id != excepto)
    if (await session.execute(repetido)).first() is not None:
        raise Repetido(f"Ya existe «{val}» en esta lista.")
    padre: str | None = None
    if categoria is Categoria.RUBRO:
        padre = texto(tipo_padre)
        existe_tipo = await session.scalar(
            select(CatalogoModel.id).where(
                CatalogoModel.categoria == Categoria.TIPO,
                CatalogoModel.valor == padre,
                CatalogoModel.activo.is_(True),
            )
        )
        if not existe_tipo:
            raise PresupuestoInvalido("Elegí a qué tipo de necesidad pertenece el rubro.")
    mult: Decimal | None = None
    if categoria is Categoria.FRECUENCIA:
        if multiplicador is None or not multiplicador.is_finite() or not 0 < multiplicador <= 366:
            raise PresupuestoInvalido("Indicá cuántas veces por año (entre 1 y 366).")
        mult = multiplicador.quantize(Decimal("0.01"))
    return val, padre, mult


async def crear_item(
    session: AsyncSession,
    alcance: Alcance,
    categoria: Categoria,
    valor: str,
    tipo_padre: str | None,
    multiplicador: Decimal | None,
) -> CatalogoModel:
    exigir_hacienda(alcance)
    val, padre, mult = await _validar_item(
        session, categoria, valor, tipo_padre, multiplicador, None
    )
    ultimo = await session.scalar(
        select(func.max(CatalogoModel.orden)).where(CatalogoModel.categoria == categoria)
    )
    fila = CatalogoModel(
        id=uuid.uuid7(),
        categoria=categoria,
        valor=val,
        tipo_padre=padre,
        multiplicador=mult,
        orden=(ultimo or 0) + 10,
        activo=True,
        actualizado_en=ahora_utc(),
        actualizado_por=firma(alcance.actor),
    )
    session.add(fila)
    evento(
        session,
        alcance.actor,
        "crear_item_catalogo",
        "catalogo",
        str(fila.id),
        {"categoria": categoria.value, "valor": val},
    )
    await session.commit()
    return fila


async def modificar_item(
    session: AsyncSession,
    alcance: Alcance,
    id_item: uuid.UUID,
    valor: str,
    tipo_padre: str | None,
    multiplicador: Decimal | None,
    activo: bool,
) -> CatalogoModel:
    """Las necesidades guardan el texto elegido: cambiar un valor no altera las ya cargadas."""
    exigir_hacienda(alcance)
    fila = await session.get(CatalogoModel, id_item, with_for_update=True)
    if fila is None:
        raise NoExiste("El valor no existe.")
    categoria = Categoria(fila.categoria)
    val, padre, mult = await _validar_item(
        session, categoria, valor, tipo_padre, multiplicador, fila.id
    )
    if categoria is Categoria.TIPO and not activo and fila.activo:
        rubros = await session.scalar(
            select(func.count()).where(
                CatalogoModel.categoria == Categoria.RUBRO,
                CatalogoModel.tipo_padre == fila.valor,
                CatalogoModel.activo.is_(True),
            )
        )
        if rubros:
            raise PresupuestoInvalido(
                f"El tipo tiene {rubros} rubros en uso. Dalos de baja o pasalos a otro tipo antes."
            )
    if categoria is Categoria.TIPO and val != fila.valor:
        # Los rubros siguen colgando del tipo renombrado.
        rubros_hijos = await session.execute(
            select(CatalogoModel).where(
                CatalogoModel.categoria == Categoria.RUBRO, CatalogoModel.tipo_padre == fila.valor
            )
        )
        for rubro in rubros_hijos.scalars():
            rubro.tipo_padre = val
    anterior = {
        "valor": fila.valor,
        "tipo_padre": fila.tipo_padre,
        "multiplicador": str(fila.multiplicador) if fila.multiplicador is not None else None,
        "activo": fila.activo,
    }
    nuevo = {
        "valor": val,
        "tipo_padre": padre,
        "multiplicador": str(mult) if mult is not None else None,
        "activo": activo,
    }
    if anterior != nuevo:
        fila.valor, fila.tipo_padre, fila.multiplicador, fila.activo = val, padre, mult, activo
        fila.actualizado_en, fila.actualizado_por = ahora_utc(), firma(alcance.actor)
        evento(
            session,
            alcance.actor,
            "modificar_item_catalogo",
            "catalogo",
            str(fila.id),
            {"categoria": categoria.value, "anterior": anterior, "nuevo": nuevo},
        )
    await session.commit()
    return fila


# --- Sectores de las partidas compartidas ---------------------------------------------------


async def listar_compartidas(session: AsyncSession) -> list[tuple[PartidaModel, list[str]]]:
    partidas = (
        (
            await session.execute(
                select(PartidaModel)
                .where(
                    PartidaModel.asignacion == "compartida",
                    PartidaModel.activo.is_(True),
                )
                .order_by(PartidaModel.codigo)
            )
        )
        .scalars()
        .all()
    )
    habilitados: dict[str, list[str]] = defaultdict(list)
    for p, s in (
        await session.execute(
            select(PartidaSectorModel.partida_codigo, PartidaSectorModel.sector_codigo).order_by(
                PartidaSectorModel.sector_codigo
            )
        )
    ).all():
        habilitados[p].append(s)
    return [(p, habilitados.get(p.codigo, [])) for p in partidas]


async def cambiar_sectores_compartida(
    session: AsyncSession, alcance: Alcance, codigo: str, sectores: list[str]
) -> list[str]:
    exigir_hacienda(alcance)
    partida = await session.get(PartidaModel, codigo)
    if partida is None or partida.asignacion != "compartida":
        raise NoExiste("La partida no existe o no es compartida.")
    elegidos = sorted(set(sectores))
    if elegidos:
        validos = set(
            (
                await session.execute(
                    select(SectorModel.codigo).where(
                        SectorModel.codigo.in_(elegidos), SectorModel.activo.is_(True)
                    )
                )
            )
            .scalars()
            .all()
        )
        if validos != set(elegidos):
            raise PresupuestoInvalido("Uno de los sectores elegidos no existe o está dado de baja.")
    anteriores = sorted(
        (
            await session.execute(
                select(PartidaSectorModel.sector_codigo).where(
                    PartidaSectorModel.partida_codigo == codigo
                )
            )
        )
        .scalars()
        .all()
    )
    if anteriores != elegidos:
        await session.execute(
            delete(PartidaSectorModel).where(PartidaSectorModel.partida_codigo == codigo)
        )
        session.add_all(
            PartidaSectorModel(partida_codigo=codigo, sector_codigo=s) for s in elegidos
        )
        evento(
            session,
            alcance.actor,
            "cambiar_sectores_compartida",
            "partida",
            codigo,
            {"anteriores": anteriores, "nuevos": elegidos},
        )
    await session.commit()
    return elegidos
