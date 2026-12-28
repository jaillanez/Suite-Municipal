"""Casos de uso de Rentas: valores de la OTA con vigencia y calculadora.

Quién:
- **Ve** los valores y usa la calculadora: la oficina de Rentas, las oficinas de consulta
  elegidas en la configuración y los administradores.
- **Opera** (normas, valores y criterios de cálculo): la oficina de Rentas o un administrador.
- **Liquida** (ver `liquidaciones`): Rentas, cualquier rubro; otra oficina, los que tenga asignados.
  Esas oficinas también ven los valores y calculan.
- **Elige** las oficinas: solo un administrador.

La calculadora no guarda nada ni emite boletas. Todo cambio de valores deja un evento en
`auditoria.evento`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.infrastructure.models import OficinaModel
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.habilitaciones.infrastructure.models import (
    ConfiguracionModel as ConfiguracionHabilitacionesModel,
)
from municipal.modules.identidad.domain.actor import Permiso
from municipal.modules.rentas.domain import calculo
from municipal.modules.rentas.domain.calculo import (
    Criterios,
    OrdenBaldio,
    Redondeo,
    Resultado,
    Tarifa,
    Vivienda,
)
from municipal.modules.rentas.domain.catalogo import (
    GRUPOS_ARANCEL,
    LARGO_ARTICULO,
    LARGO_NOMBRE_NORMA,
    RentasInvalida,
    TipoValor,
    ValorCargado,
    es_arancel,
    leer_multiplicadores,
    validar_valor,
    vigentes,
)
from municipal.modules.rentas.domain.vigencia import fecha_de_trabajo
from municipal.modules.rentas.infrastructure.models import (
    ConceptoModel,
    ConfiguracionModel,
    NormaModel,
    RubroOficinaModel,
    ValorModel,
)
from municipal.shared.domain.tiempo import ahora_utc


class NoExiste(LookupError):
    pass


class Repetido(ValueError):
    pass


class SinPermisoRentas(PermissionError):
    pass


SIN_VER = (
    "Rentas la consultan la oficina de Rentas, las oficinas habilitadas para consultarla y los "
    "administradores."
)
SIN_OPERAR = "Esto lo hace un integrante de la oficina de Rentas o un administrador."


def hoy() -> date:
    """La fecha de trabajo de Rentas: ver `domain/vigencia.py`."""
    return fecha_de_trabajo(_hoy())


# --- Configuración y acceso --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Acceso:
    config: ConfiguracionModel
    ve: bool
    opera: bool
    configura: bool  # administrador: elige las oficinas
    rubros: frozenset[str]  # los que puede liquidar
    ve_todas: bool  # ve las liquidaciones de todos los rubros
    # El registro de contribuyentes, inmuebles y comercios es uno solo para Rentas y Comercio.
    ve_registro: bool
    edita_contribuyentes: bool
    edita_inmuebles: bool
    edita_comercios: bool
    ve_deuda: bool  # cuotas, planes, liquidaciones y pagos


async def acceso(session: AsyncSession, alcance: Alcance) -> Acceso:
    cfg = await session.get(ConfiguracionModel, 1)
    if cfg is None:  # la migración siembra la fila
        raise NoExiste("Falta la configuración de Rentas.")
    admin = alcance.actor.puede(Permiso.CONFIGURAR)
    opera = admin or bool(cfg.oficina_rentas and cfg.oficina_rentas in alcance.oficinas)
    consulta = bool(set(cfg.oficinas_consulta) & set(alcance.oficinas))
    if opera:
        rubros = GRUPOS_ARANCEL
    else:
        propios = await session.scalars(
            select(RubroOficinaModel.grupo).where(
                RubroOficinaModel.oficina_codigo.in_(alcance.oficinas)
            )
        )
        rubros = frozenset(propios.all())
    comercio = await _es_de_comercio(session, alcance)
    carga_comercio = comercio and cfg.comercio_carga
    return Acceso(
        config=cfg,
        ve=opera or consulta or bool(rubros),
        opera=opera,
        configura=admin,
        rubros=rubros,
        ve_todas=opera or consulta,
        ve_registro=opera or consulta or comercio,
        edita_contribuyentes=opera or carga_comercio,
        edita_inmuebles=opera,
        edita_comercios=opera or carga_comercio,
        ve_deuda=opera or consulta or (comercio and cfg.comercio_ve_deuda),
    )


async def _es_de_comercio(session: AsyncSession, alcance: Alcance) -> bool:
    """La oficina de Comercio es la que se elige en Habilitaciones."""
    oficina = await session.scalar(select(ConfiguracionHabilitacionesModel.oficina_comercio))
    return bool(oficina and oficina in alcance.oficinas)


async def _exigir_ve(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoRentas(SIN_VER)
    return a


async def _exigir_opera(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.opera:
        raise SinPermisoRentas(SIN_OPERAR)
    return a


async def configuracion(
    session: AsyncSession, alcance: Alcance
) -> tuple[ConfiguracionModel, dict[str, str], dict[str, list[str]]]:
    """La configuración, las oficinas activas (código → nombre) y las que liquidan cada rubro."""
    a = await _exigir_ve(session, alcance)
    filas = await session.execute(
        select(OficinaModel.codigo, OficinaModel.nombre)
        .where(OficinaModel.activa)
        .order_by(OficinaModel.nombre)
    )
    return a.config, {codigo: nombre for codigo, nombre in filas}, await _rubros(session)


async def _rubros(session: AsyncSession) -> dict[str, list[str]]:
    filas = await session.scalars(
        select(RubroOficinaModel).order_by(
            RubroOficinaModel.grupo, RubroOficinaModel.oficina_codigo
        )
    )
    rubros: dict[str, list[str]] = {}
    for f in filas.all():
        rubros.setdefault(f.grupo, []).append(f.oficina_codigo)
    return rubros


def _config_dict(cfg: ConfiguracionModel) -> dict[str, Any]:
    return {
        "oficina_rentas": cfg.oficina_rentas,
        "oficinas_consulta": list(cfg.oficinas_consulta),
        "redondeo": cfg.redondeo,
        "orden_baldio": cfg.orden_baldio,
        "aplica_tope": cfg.aplica_tope,
        "dias_vencimiento": cfg.dias_vencimiento,
        "comercio_carga": cfg.comercio_carga,
        "comercio_ve_deuda": cfg.comercio_ve_deuda,
    }


async def actualizar_configuracion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    oficina_rentas: str,
    oficinas_consulta: Sequence[str],
    redondeo: Redondeo,
    orden_baldio: OrdenBaldio,
    aplica_tope: bool,
    dias_vencimiento: int,
    rubros: Mapping[str, Sequence[str]],
    comercio_carga: bool,
    comercio_ve_deuda: bool,
) -> None:
    a = await _exigir_opera(session, alcance)
    cfg = a.config
    rubros_antes = await _rubros(session)
    anterior = _config_dict(cfg) | {"rubros": rubros_antes}
    oficina = oficina_rentas.strip()
    consulta = sorted({o.strip() for o in oficinas_consulta if o.strip()})
    rubros_nuevos = {g: sorted(set(o)) for g, o in sorted(rubros.items()) if o}
    if not set(rubros_nuevos) <= GRUPOS_ARANCEL:
        raise RentasInvalida("Uno de los rubros no existe.")
    if not 0 <= dias_vencimiento <= 365:
        raise RentasInvalida("Los días para pagar van de 0 a 365.")
    de_comercio = (comercio_carga, comercio_ve_deuda)
    if de_comercio != (cfg.comercio_carga, cfg.comercio_ve_deuda):
        if not a.configura:
            raise SinPermisoRentas("Lo que puede hacer Comercio lo elige un administrador.")
        cfg.comercio_carga, cfg.comercio_ve_deuda = de_comercio
    if (
        oficina != cfg.oficina_rentas
        or consulta != sorted(cfg.oficinas_consulta)
        or rubros_nuevos != rubros_antes
    ):
        if not a.configura:
            raise SinPermisoRentas("Las oficinas de Rentas las elige un administrador.")
        elegidas = {o for lista in rubros_nuevos.values() for o in lista}
        for codigo in sorted({*([oficina] if oficina else []), *consulta, *elegidas}):
            of = await session.get(OficinaModel, codigo)
            if of is None or not of.activa:
                raise RentasInvalida(f"La oficina {codigo} no existe o está inactiva.")
        cfg.oficina_rentas = oficina
        cfg.oficinas_consulta = consulta
        await session.execute(delete(RubroOficinaModel))
        session.add_all(
            RubroOficinaModel(grupo=g, oficina_codigo=o)
            for g, lista in rubros_nuevos.items()
            for o in lista
        )
    cfg.dias_vencimiento = dias_vencimiento
    cfg.redondeo = redondeo.value
    cfg.orden_baldio = orden_baldio.value
    cfg.aplica_tope = aplica_tope
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "rentas.configuracion",
        "configuracion",
        "1",
        {"anterior": anterior, "nueva": _config_dict(cfg) | {"rubros": rubros_nuevos}},
    )
    await session.commit()


# --- Normas ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosNorma:
    nombre: str
    vigente_desde: date
    numero: str = ""
    fecha_sancion: date | None = None
    confirmada: bool = False


async def listar_normas(session: AsyncSession, alcance: Alcance) -> list[tuple[NormaModel, int]]:
    await _exigir_ve(session, alcance)
    filas = await session.execute(
        select(NormaModel, func.count(ValorModel.concepto_codigo))
        .outerjoin(ValorModel, ValorModel.norma_id == NormaModel.id)
        .group_by(NormaModel.id)
        .order_by(NormaModel.vigente_desde.desc())
    )
    return [(n, c) for n, c in filas]


async def _norma(session: AsyncSession, norma_id: uuid.UUID) -> NormaModel:
    n = await session.get(NormaModel, norma_id, with_for_update=True)
    if n is None:
        raise NoExiste("Esa norma no existe.")
    return n


async def _norma_editable(session: AsyncSession, norma_id: uuid.UUID) -> NormaModel:
    n = await _norma(session, norma_id)
    if n.confirmada:
        raise RentasInvalida(
            "Esta norma está confirmada y sus valores no se cambian. Si hubo un error, primero "
            "sacale la confirmación; si cambió un valor, cargá una norma nueva con su fecha."
        )
    return n


def _norma_dict(n: NormaModel) -> dict[str, Any]:
    return {
        "nombre": n.nombre,
        "numero": n.numero,
        "fecha_sancion": n.fecha_sancion.isoformat() if n.fecha_sancion else None,
        "vigente_desde": n.vigente_desde.isoformat(),
        "confirmada": n.confirmada,
    }


def _completar(n: NormaModel, d: DatosNorma, firma: str) -> None:
    nombre = " ".join(d.nombre.split())
    numero = " ".join(d.numero.split())
    if not nombre or len(nombre) > LARGO_NOMBRE_NORMA:
        raise RentasInvalida("Escribí el nombre de la norma, por ejemplo «OTA 2028».")
    if len(numero) > 40:
        raise RentasInvalida("El número de la norma es demasiado largo.")
    n.nombre = nombre
    n.numero = numero
    n.fecha_sancion = d.fecha_sancion
    n.vigente_desde = d.vigente_desde
    n.confirmada = d.confirmada
    n.actualizado_en = ahora_utc()
    n.actualizado_por = firma


async def _guardar_norma(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya hay una norma que rige desde esa fecha.") from exc


async def crear_norma(
    session: AsyncSession, alcance: Alcance, datos: DatosNorma, copiar_de: uuid.UUID | None
) -> uuid.UUID:
    """Sin `copiar_de` arranca vacía: rige solo lo que se le cargue y el resto sigue como estaba."""
    await _exigir_opera(session, alcance)
    if datos.confirmada:
        raise RentasInvalida("Primero cargá los valores y después confirmá la norma.")
    n = NormaModel(id=uuid.uuid4())
    _completar(n, datos, _firma(alcance.actor))
    session.add(n)
    await _guardar_norma(session)
    if copiar_de is not None:
        origen = await _norma(session, copiar_de)
        filas = await session.scalars(select(ValorModel).where(ValorModel.norma_id == origen.id))
        for v in filas.all():
            session.add(
                ValorModel(
                    norma_id=n.id,
                    concepto_codigo=v.concepto_codigo,
                    valor=v.valor,
                    articulo=v.articulo,
                )
            )
    _evento(
        session,
        alcance.actor,
        "rentas.norma_creada",
        "norma",
        str(n.id),
        _norma_dict(n) | {"copiada_de": str(copiar_de) if copiar_de else None},
    )
    await session.commit()
    return n.id


async def actualizar_norma(
    session: AsyncSession, alcance: Alcance, norma_id: uuid.UUID, datos: DatosNorma
) -> None:
    await _exigir_opera(session, alcance)
    n = await _norma(session, norma_id)
    anterior = _norma_dict(n)
    if n.confirmada and datos.confirmada and datos.vigente_desde != n.vigente_desde:
        raise RentasInvalida(
            "La norma está confirmada: para cambiar desde cuándo rige, primero sacale la "
            "confirmación."
        )
    _completar(n, datos, _firma(alcance.actor))
    await _guardar_norma(session)
    _evento(
        session,
        alcance.actor,
        "rentas.norma_modificada",
        "norma",
        str(norma_id),
        {"anterior": anterior, "nueva": _norma_dict(n)},
    )
    await session.commit()


async def borrar_norma(session: AsyncSession, alcance: Alcance, norma_id: uuid.UUID) -> None:
    await _exigir_opera(session, alcance)
    n = await _norma_editable(session, norma_id)
    if (await session.scalar(select(func.count()).select_from(NormaModel))) == 1:
        raise RentasInvalida("Es la única norma cargada: sin ella no se puede calcular nada.")
    filas = await session.scalars(select(ValorModel).where(ValorModel.norma_id == n.id))
    valores = {v.concepto_codigo: str(v.valor) for v in filas.all()}
    datos = _norma_dict(n) | {"valores": valores}
    await session.delete(n)
    _evento(session, alcance.actor, "rentas.norma_borrada", "norma", str(norma_id), datos)
    await session.commit()


# --- Valores -----------------------------------------------------------------------------------


async def conceptos(session: AsyncSession) -> list[ConceptoModel]:
    filas = await session.scalars(select(ConceptoModel).order_by(ConceptoModel.orden))
    return list(filas.all())


async def valores_de_norma(
    session: AsyncSession, alcance: Alcance, norma_id: uuid.UUID
) -> tuple[NormaModel, list[ConceptoModel], dict[str, ValorModel]]:
    await _exigir_ve(session, alcance)
    n = await session.get(NormaModel, norma_id)
    if n is None:
        raise NoExiste("Esa norma no existe.")
    filas = await session.scalars(select(ValorModel).where(ValorModel.norma_id == norma_id))
    return n, await conceptos(session), {v.concepto_codigo: v for v in filas.all()}


async def _concepto(session: AsyncSession, codigo: str) -> ConceptoModel:
    c = await session.get(ConceptoModel, codigo)
    if c is None:
        raise NoExiste("Ese concepto no existe.")
    return c


async def guardar_valor(
    session: AsyncSession,
    alcance: Alcance,
    norma_id: uuid.UUID,
    codigo: str,
    texto: str,
    articulo: str,
) -> None:
    await _exigir_opera(session, alcance)
    await _norma_editable(session, norma_id)
    c = await _concepto(session, codigo)
    valor = validar_valor(codigo, TipoValor(c.tipo), texto)
    articulo = " ".join(articulo.split())
    if len(articulo) > LARGO_ARTICULO:
        raise RentasInvalida("El artículo es demasiado largo.")
    fila = await session.get(ValorModel, (norma_id, codigo))
    anterior = None
    if fila is None:
        session.add(
            ValorModel(norma_id=norma_id, concepto_codigo=codigo, valor=valor, articulo=articulo)
        )
    else:
        anterior = {"valor": str(fila.valor), "articulo": fila.articulo}
        fila.valor = valor
        fila.articulo = articulo
    _evento(
        session,
        alcance.actor,
        "rentas.valor_guardado",
        "norma",
        str(norma_id),
        {
            "concepto": codigo,
            "anterior": anterior,
            "nuevo": {"valor": str(valor), "articulo": articulo},
        },
    )
    await session.commit()


async def quitar_valor(
    session: AsyncSession, alcance: Alcance, norma_id: uuid.UUID, codigo: str
) -> None:
    """El concepto deja de estar en esta norma: vuelve a regir el de la norma anterior, si hay."""
    await _exigir_opera(session, alcance)
    await _norma_editable(session, norma_id)
    fila = await session.get(ValorModel, (norma_id, codigo))
    if fila is None:
        raise NoExiste("Ese valor no está cargado en esta norma.")
    datos = {"concepto": codigo, "valor": str(fila.valor), "articulo": fila.articulo}
    await session.delete(fila)
    _evento(session, alcance.actor, "rentas.valor_quitado", "norma", str(norma_id), datos)
    await session.commit()


async def _vigentes(session: AsyncSession, fecha: date) -> dict[str, ValorCargado]:
    filas = await session.execute(
        select(ValorModel, NormaModel)
        .join(NormaModel, NormaModel.id == ValorModel.norma_id)
        .where(NormaModel.vigente_desde <= fecha)
    )
    return vigentes(
        [
            ValorCargado(v.concepto_codigo, v.valor, v.articulo, n.id, n.nombre, n.vigente_desde)
            for v, n in filas
        ],
        fecha,
    )


async def valores_vigentes(
    session: AsyncSession, alcance: Alcance, fecha: date
) -> tuple[list[ConceptoModel], dict[str, ValorCargado]]:
    await _exigir_ve(session, alcance)
    return await conceptos(session), await _vigentes(session, fecha)


# --- Calculadora -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Calculo:
    resultado: Resultado
    normas: list[str]


async def _preparar(
    session: AsyncSession, alcance: Alcance, fecha: date
) -> tuple[Tarifa, Criterios, list[str]]:
    a = await _exigir_ve(session, alcance)
    return await _tarifa(session, a.config, fecha)


async def _tarifa(
    session: AsyncSession, config: ConfiguracionModel, fecha: date
) -> tuple[Tarifa, Criterios, list[str]]:
    valores = await _vigentes(session, fecha)
    if "utm" not in valores:
        primera = await session.scalar(select(func.min(NormaModel.vigente_desde)))
        desde = f" Los valores cargados rigen desde el {primera:%d/%m/%Y}." if primera else ""
        raise RentasInvalida(f"No hay valores cargados para esa fecha.{desde}")
    filas = await session.scalars(
        select(NormaModel)
        .where(NormaModel.id.in_({v.norma_id for v in valores.values()}))
        .order_by(NormaModel.vigente_desde.desc())
    )
    normas = list(filas.all())
    criterios = Criterios(
        Redondeo(config.redondeo), OrdenBaldio(config.orden_baldio), config.aplica_tope
    )
    return (
        Tarifa(valores),
        criterios,
        [f"{n.nombre} ({n.numero})" if n.numero else n.nombre for n in normas],
    )


async def tarifa_vigente(session: AsyncSession, fecha: date) -> tuple[Tarifa, str]:
    """Los valores de esa fecha y el nombre de las normas, para otro módulo que liquida con ellos.
    Los permisos los controla ese módulo."""
    cfg = await session.get(ConfiguracionModel, 1)
    if cfg is None:
        raise NoExiste("Falta la configuración de Rentas.")
    tarifa, _, normas = await _tarifa(session, cfg, fecha)
    return tarifa, " y ".join(normas)


async def calcular_inmueble(
    session: AsyncSession, alcance: Alcance, fecha: date, **datos: Any
) -> Calculo:
    t, criterios, normas = await _preparar(session, alcance, fecha)
    return Calculo(calculo.inmueble(t, criterios, **datos), normas)


async def calcular_comercio(
    session: AsyncSession, alcance: Alcance, fecha: date, **datos: Any
) -> Calculo:
    t, criterios, normas = await _preparar(session, alcance, fecha)
    return Calculo(calculo.comercio(t, criterios, **datos), normas)


async def calcular_arancel(
    session: AsyncSession,
    alcance: Alcance,
    fecha: date,
    codigo: str,
    cantidades: Sequence[str],
    vivienda: Vivienda | None = None,
) -> Calculo:
    t, _, normas = await _preparar(session, alcance, fecha)
    _, r = await resolver_arancel(session, t, codigo, cantidades, vivienda)
    return Calculo(r, normas)


async def resolver_arancel(
    session: AsyncSession,
    t: Tarifa,
    codigo: str,
    cantidades: Sequence[str],
    vivienda: Vivienda | None = None,
) -> tuple[ConceptoModel, Resultado]:
    c = await _concepto(session, codigo)
    if not es_arancel(c.grupo, c.tipo):
        raise RentasInvalida("Ese valor no se liquida con la calculadora de aranceles.")
    r = calculo.arancel(
        t,
        codigo,
        c.nombre,
        TipoValor(c.tipo),
        leer_multiplicadores(c.multiplicadores),
        cantidades,
        vivienda,
    )
    if c.nota:
        r.avisos.append(c.nota)
    return c, r
