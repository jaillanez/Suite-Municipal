"""Casos de uso de Flota (traídos de suite-tarjeta y adaptados a 1908).

Quién:
- **Ve** el padrón, las fichas, los pedidos y la configuración: la oficina de Flota, las oficinas
  de consulta que se elijan en la configuración y los administradores.
- **Opera** (alta, correcciones, documentos, lecturas, choferes, importaciones, pedidos de
  mantenimiento, sedes/áreas/tipos y parámetros): la oficina de Flota o un administrador.
- **Elige** la oficina de Flota y las de consulta: solo un administrador.

Toda acción que cambia datos deja un evento en `auditoria.evento` y, si es de una unidad, una línea
en su legajo.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.infrastructure.models import OficinaModel
from municipal.modules.flota.domain.catalogo import (
    TIPOS_PROTEGIDOS,
    ClaseCatalogo,
    codigo_desde_nombre,
    mismo_nombre,
    normalizar_nombre,
    sigla_libre,
    sigla_sugerida,
    validar_sigla,
)
from municipal.modules.flota.domain.importacion import ETIQUETA_CAMPO, fecha, tipo_unidad
from municipal.modules.flota.domain.reglas import (
    CAMPOS_UNIDAD,
    Documento,
    EstadoPedido,
    EstadoUnidad,
    FlotaInvalida,
    OrigenDato,
    OrigenPedido,
    Prioridad,
    Procedencia,
    Resumen,
    TipoDocumento,
    TipoEvidencia,
    campo_vacio,
    codigo_interno,
    codigo_qr_valido,
    convertir,
    generar_codigo_qr,
    normalizar_dominio,
    numero_pedido,
    prefijo_codigo,
    prioridad_sugerida,
    puede_escribir,
    resumir,
    telefono_chofer,
    validar_archivo,
)
from municipal.modules.flota.infrastructure.models import (
    AltaIdempotenciaModel,
    AsignacionModel,
    CatalogoModel,
    ConfiguracionModel,
    CorrelativoModel,
    DocumentoModel,
    EvidenciaModel,
    LecturaModel,
    LegajoModel,
    PedidoModel,
    PolizaItemModel,
    ProcedenciaModel,
    UnidadModel,
)
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.identidad.domain.actor import Permiso
from municipal.shared.domain.tiempo import ahora_utc

_ORIGEN_LEGAJO = {
    "MANUAL": "cargado a mano",
    "IMPORTACION": "planilla patrimonial",
    "FUENTE_EXTERNA": "póliza del seguro",
}


def hoy() -> date:
    """La fecha calendario de hoy en el municipio."""
    return _hoy()


class NoExiste(LookupError):
    pass


class Repetido(ValueError):
    pass


class SinPermisoFlota(PermissionError):
    pass


SIN_VER = (
    "Flota la consultan la oficina de Flota, las oficinas habilitadas para consultarla y los "
    "administradores."
)
SIN_OPERAR = "Esto lo hace un integrante de la oficina de Flota o un administrador."
CONFIANZA_IMPORTACION = 95
CONFIANZA_FUENTE = 90  # la póliza es confiable, pero no reemplaza lo confirmado a mano


# --- Configuración y acceso --------------------------------------------------------------------


async def configuracion(session: AsyncSession) -> ConfiguracionModel:
    fila = await session.get(ConfiguracionModel, 1)
    if fila is None:  # la migración siembra la fila
        raise NoExiste("Falta la configuración de Flota.")
    return fila


@dataclass(frozen=True, slots=True)
class Acceso:
    config: ConfiguracionModel
    ve: bool
    opera: bool
    configura: bool  # administrador: elige las oficinas


async def acceso(session: AsyncSession, alcance: Alcance) -> Acceso:
    cfg = await configuracion(session)
    admin = alcance.actor.puede(Permiso.CONFIGURAR)
    opera = admin or bool(cfg.oficina_flota and cfg.oficina_flota in alcance.oficinas)
    ve = opera or bool(set(cfg.oficinas_consulta) & set(alcance.oficinas))
    return Acceso(cfg, ve, opera, admin)


async def _exigir_ve(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoFlota(SIN_VER)
    return a


async def _exigir_opera(session: AsyncSession, alcance: Alcance) -> Acceso:
    a = await acceso(session, alcance)
    if not a.opera:
        raise SinPermisoFlota(SIN_OPERAR)
    return a


def _criticos(cfg: ConfiguracionModel) -> set[TipoDocumento]:
    return {TipoDocumento(c) for c in cfg.criticos if c in TipoDocumento.__members__}


async def actualizar_configuracion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    oficina_flota: str,
    oficinas_consulta: Sequence[str],
    dias_aviso: dict[str, int],
    criticos: Sequence[str],
    fuente_seguro: bool,
    telefono_contacto: str,
) -> ConfiguracionModel:
    """Las oficinas las elige un administrador; los parámetros, también la oficina de Flota."""
    a = await _exigir_opera(session, alcance)
    cfg = a.config
    anterior = _config_dict(cfg)
    oficina = (oficina_flota or "").strip()
    consulta = sorted({o.strip() for o in oficinas_consulta if o.strip()})
    if oficina != cfg.oficina_flota or consulta != sorted(cfg.oficinas_consulta):
        if not a.configura:
            raise SinPermisoFlota("Las oficinas de Flota las elige un administrador.")
        for codigo in ([oficina] if oficina else []) + consulta:
            of = await session.get(OficinaModel, codigo)
            if of is None or not of.activa:
                raise FlotaInvalida(f"La oficina {codigo} no existe o está inactiva.")
        cfg.oficina_flota = oficina
        cfg.oficinas_consulta = consulta
    dias: dict[str, int] = {}
    for t in TipoDocumento:
        valor = int(dias_aviso.get(t.value, cfg.dias_aviso.get(t.value, 30)))
        if not 0 <= valor <= 365:
            raise FlotaInvalida("Los días de aviso van de 0 a 365.")
        dias[t.value] = valor
    cfg.dias_aviso = dias
    invalidos = [c for c in criticos if c not in TipoDocumento.__members__]
    if invalidos:
        raise FlotaInvalida(f"Documento desconocido: {', '.join(invalidos)}.")
    cfg.criticos = sorted(set(criticos))
    cfg.fuente_seguro = fuente_seguro
    tel = " ".join((telefono_contacto or "").split())
    if len(tel) > 40:
        raise FlotaInvalida("El teléfono de contacto es demasiado largo.")
    cfg.telefono_contacto = tel
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "flota.configuracion",
        "configuracion",
        "1",
        {"anterior": anterior, "nueva": _config_dict(cfg)},
    )
    await session.commit()
    return cfg


def _config_dict(cfg: ConfiguracionModel) -> dict[str, Any]:
    return {
        "oficina_flota": cfg.oficina_flota,
        "oficinas_consulta": list(cfg.oficinas_consulta),
        "dias_aviso": dict(cfg.dias_aviso),
        "criticos": list(cfg.criticos),
        "fuente_seguro": cfg.fuente_seguro,
        "telefono_contacto": cfg.telefono_contacto,
    }


# --- Sedes, áreas y tipos ----------------------------------------------------------------------


async def _items(session: AsyncSession, clase: ClaseCatalogo) -> list[CatalogoModel]:
    consulta = (
        select(CatalogoModel)
        .where(CatalogoModel.clase == clase.value)
        .order_by(CatalogoModel.orden, CatalogoModel.nombre)
    )
    return list((await session.execute(consulta)).scalars().all())


def _columna_uso(clase: ClaseCatalogo) -> Any:
    if clase is ClaseCatalogo.TIPO:
        return UnidadModel.tipo
    return UnidadModel.sede if clase is ClaseCatalogo.SEDE else UnidadModel.area_asignada


def _valor_uso(item: CatalogoModel) -> str:
    return item.codigo if item.clase == ClaseCatalogo.TIPO.value else item.nombre


async def _en_uso(session: AsyncSession, clase: ClaseCatalogo, valor: str) -> int:
    col = _columna_uso(clase)
    return int((await session.execute(select(func.count()).where(col == valor))).scalar_one())


async def listar_catalogo(
    session: AsyncSession, alcance: Alcance, clase: ClaseCatalogo
) -> list[tuple[CatalogoModel, int]]:
    await _exigir_ve(session, alcance)
    col = _columna_uso(clase)
    usos = dict((await session.execute(select(col, func.count()).group_by(col))).tuples().all())
    return [(it, int(usos.get(_valor_uso(it), 0))) for it in await _items(session, clase)]


async def _buscar(session: AsyncSession, clase: ClaseCatalogo, texto: str) -> CatalogoModel | None:
    for it in await _items(session, clase):
        if it.codigo == texto or mismo_nombre(it.nombre, texto):
            return it
    return None


async def codigo_tipo(session: AsyncSession, texto: str) -> str:
    """Código del tipo desde un código, un nombre de la tabla o un sinónimo de planilla
    («Pick-up» → LIVIANO). Un tipo desactivado no se acepta para datos nuevos."""
    limpio = str(texto or "").strip()
    if not limpio:
        raise FlotaInvalida("Falta el tipo de unidad.")
    # Primero la tabla tal cual (un tipo propio gana sobre los sinónimos: «Camión regador» no es
    # «Camión»); después los sinónimos.
    for candidato in (limpio, tipo_unidad(limpio)):
        it = await _buscar(session, ClaseCatalogo.TIPO, candidato) if candidato else None
        if it is None:
            continue
        if not it.activo:
            raise FlotaInvalida(f"Tipo: «{it.nombre}» está desactivado en Configuración.")
        return it.codigo
    activos = [i.nombre for i in await _items(session, ClaseCatalogo.TIPO) if i.activo]
    raise FlotaInvalida(
        f"Tipo: «{limpio}» no está en Flota → Configuración → Tipos ({', '.join(activos)})."
    )


async def nombre_catalogo(
    session: AsyncSession, clase: ClaseCatalogo, texto: str, *, crear: bool
) -> str:
    """Nombre de sede o área tal como está en la tabla. Si no existe y `crear`, se agrega (una
    planilla nueva no se rechaza por una sede que todavía nadie cargó)."""
    limpio = normalizar_nombre(texto)
    it = await _buscar(session, clase, limpio)
    if it is not None:
        return it.nombre
    if crear:
        usadas = {i.sigla for i in await _items(session, clase) if i.sigla}
        session.add(
            CatalogoModel(
                id=uuid.uuid4(),
                clase=clase.value,
                codigo=codigo_desde_nombre(limpio),
                nombre=limpio,
                sigla=sigla_libre(clase, limpio, usadas),
                activo=True,
                orden=0,
            )
        )
        await session.flush()
    return limpio


async def _sigla_de(session: AsyncSession, clase: ClaseCatalogo, valor: str) -> str:
    it = await _buscar(session, clase, valor) if valor else None
    return it.sigla if it and it.sigla else sigla_sugerida(clase, valor)


async def nombres_tipo(session: AsyncSession) -> dict[str, str]:
    return {i.codigo: i.nombre for i in await _items(session, ClaseCatalogo.TIPO)}


@dataclass(frozen=True, slots=True)
class DatosItem:
    nombre: str
    sigla: str = ""
    activo: bool = True
    orden: int = 0


async def _repetido(
    session: AsyncSession, clase: ClaseCatalogo, nombre: str, codigo: str, salvo: uuid.UUID | None
) -> None:
    for otro in await _items(session, clase):
        if otro.id != salvo and (mismo_nombre(otro.nombre, nombre) or otro.codigo == codigo):
            raise Repetido(f"Ya existe «{otro.nombre}».")


async def _sigla_item(
    session: AsyncSession, clase: ClaseCatalogo, nombre: str, pedida: str, salvo: uuid.UUID | None
) -> str:
    """La sigla va en el código interno: dos sedes (o dos tipos) no pueden compartirla."""
    usadas = {i.sigla: i.nombre for i in await _items(session, clase) if i.id != salvo and i.sigla}
    if not pedida.strip():
        return sigla_libre(clase, nombre, set(usadas))
    sigla = validar_sigla(clase, pedida)
    if sigla in usadas:
        raise Repetido(f"La sigla {sigla} ya la usa «{usadas[sigla]}».")
    return sigla


async def crear_item(
    session: AsyncSession, alcance: Alcance, clase: ClaseCatalogo, datos: DatosItem
) -> CatalogoModel:
    await _exigir_opera(session, alcance)
    nombre = normalizar_nombre(datos.nombre)
    codigo = codigo_desde_nombre(nombre)
    await _repetido(session, clase, nombre, codigo, None)
    item = CatalogoModel(
        id=uuid.uuid4(),
        clase=clase.value,
        codigo=codigo,
        nombre=nombre,
        sigla=await _sigla_item(session, clase, nombre, datos.sigla, None),
        activo=datos.activo,
        orden=datos.orden,
    )
    session.add(item)
    _evento(
        session,
        alcance.actor,
        "flota.catalogo.alta",
        "catalogo",
        str(item.id),
        {"clase": clase.value, "nombre": nombre, "sigla": item.sigla},
    )
    await session.commit()
    return item


async def _item(session: AsyncSession, clase: ClaseCatalogo, id_item: uuid.UUID) -> CatalogoModel:
    item = await session.get(CatalogoModel, id_item)
    if item is None or item.clase != clase.value:
        raise NoExiste("No existe ese ítem de la configuración.")
    return item


async def editar_item(
    session: AsyncSession,
    alcance: Alcance,
    clase: ClaseCatalogo,
    id_item: uuid.UUID,
    datos: DatosItem,
) -> CatalogoModel:
    """Corregir el nombre de una sede o un área lo corrige en las unidades. El código del tipo no
    cambia (lo guardan las unidades)."""
    await _exigir_opera(session, alcance)
    item = await _item(session, clase, id_item)
    anterior = {"nombre": item.nombre, "sigla": item.sigla, "activo": item.activo}
    nombre = normalizar_nombre(datos.nombre)
    if clase is ClaseCatalogo.TIPO:
        await _repetido(session, clase, nombre, item.codigo, item.id)
        if not datos.activo and item.codigo in TIPOS_PROTEGIDOS:
            raise FlotaInvalida(f"«{item.nombre}» lo usa el sistema; no se puede desactivar.")
    else:
        await _repetido(session, clase, nombre, codigo_desde_nombre(nombre), item.id)
        if nombre != item.nombre:
            col = _columna_uso(clase)
            await session.execute(
                update(UnidadModel).where(col == item.nombre).values({col.key: nombre})
            )
        item.codigo = codigo_desde_nombre(nombre)
    item.nombre = nombre
    if datos.sigla.strip() and datos.sigla.strip().upper() != item.sigla:
        item.sigla = await _sigla_item(session, clase, nombre, datos.sigla, item.id)
    elif not item.sigla:
        item.sigla = await _sigla_item(session, clase, nombre, "", item.id)
    item.activo = datos.activo
    item.orden = datos.orden
    _evento(
        session,
        alcance.actor,
        "flota.catalogo.cambio",
        "catalogo",
        str(item.id),
        {
            "clase": clase.value,
            "anterior": anterior,
            "nuevo": {"nombre": item.nombre, "sigla": item.sigla, "activo": item.activo},
        },
    )
    await session.commit()
    return item


async def eliminar_item(
    session: AsyncSession, alcance: Alcance, clase: ClaseCatalogo, id_item: uuid.UUID
) -> None:
    """Lo que está en uso no se borra: se desactiva (deja de ofrecerse pero no se pierde)."""
    await _exigir_opera(session, alcance)
    item = await _item(session, clase, id_item)
    if clase is ClaseCatalogo.TIPO and item.codigo in TIPOS_PROTEGIDOS:
        raise FlotaInvalida(f"«{item.nombre}» lo usa el sistema; no se puede borrar.")
    n = await _en_uso(session, clase, _valor_uso(item))
    if n:
        raise Repetido(
            f"«{item.nombre}» lo usan {n} unidad{'es' if n != 1 else ''}. "
            "Desactivalo para que no se ofrezca más, o cambiá esas unidades primero."
        )
    await session.execute(delete(CatalogoModel).where(CatalogoModel.id == item.id))
    _evento(
        session,
        alcance.actor,
        "flota.catalogo.baja",
        "catalogo",
        str(item.id),
        {"clase": clase.value, "nombre": item.nombre},
    )
    await session.commit()


# --- Datos con procedencia, fotos y legajo -----------------------------------------------------


async def _procedencias(session: AsyncSession, id_unidad: uuid.UUID) -> dict[str, ProcedenciaModel]:
    consulta = select(ProcedenciaModel).where(ProcedenciaModel.unidad_id == id_unidad)
    return {p.campo: p for p in (await session.execute(consulta)).scalars().all()}


async def normalizar(session: AsyncSession, campo: str, valor: object, *, crear: bool) -> object:
    """`convertir` + las tablas de configuración: el tipo tiene que existir y la sede o el área
    se escriben como están cargadas (y se agregan si no estaban, cuando `crear`)."""
    if campo == "tipo":
        return await codigo_tipo(session, str(valor or ""))
    if campo in ("sede", "area_asignada"):
        if not str(valor or "").strip():
            return ""
        clase = ClaseCatalogo.SEDE if campo == "sede" else ClaseCatalogo.AREA
        return await nombre_catalogo(session, clase, str(valor), crear=crear)
    return convertir(campo, valor)


def _texto(valor: object) -> str:
    if hasattr(valor, "value"):
        return str(valor.value)
    return "" if valor is None else str(valor)


def _legajo(
    session: AsyncSession,
    id_unidad: uuid.UUID,
    tipo: str,
    detalle: str,
    *,
    por: str,
    datos: dict[str, Any] | None = None,
) -> None:
    session.add(
        LegajoModel(
            id=uuid.uuid4(),
            unidad_id=id_unidad,
            fecha=ahora_utc(),
            tipo=tipo,
            detalle=detalle,
            por=por,
            datos=datos or {},
        )
    )


async def aplicar(
    session: AsyncSession,
    unidad: UnidadModel,
    campo: str,
    valor: object,
    *,
    origen: OrigenDato,
    confianza: int,
    por: str,
    confirmado: bool = False,
) -> bool:
    """Escribe el campo si la regla de procedencia lo permite. Devuelve si lo escribió."""
    procs = await _procedencias(session, unidad.id)
    actual = procs.get(campo)
    previa = Procedencia(OrigenDato(actual.origen), actual.confirmado) if actual else None
    if not puede_escribir(previa, origen=origen, vacio=campo_vacio(campo, getattr(unidad, campo))):
        return False
    convertido = await normalizar(session, campo, valor, crear=True)
    anterior = getattr(unidad, campo)
    setattr(unidad, campo, _texto(convertido) if campo != "anio" else convertido)
    if actual is None:
        actual = ProcedenciaModel(unidad_id=unidad.id, campo=campo)
        session.add(actual)
    actual.origen = origen.value
    actual.confianza = max(0, min(100, confianza))
    actual.confirmado = confirmado
    actual.actualizado_en = ahora_utc()
    if _texto(anterior) != _texto(convertido):
        _legajo(
            session,
            unidad.id,
            "dato",
            f"{ETIQUETA_CAMPO.get(campo, campo)}: {_texto(convertido) or '(vacío)'} "
            f"({_ORIGEN_LEGAJO.get(origen.value, 'foto, en suite-tarjeta')})",
            por=por,
            datos={"campo": campo, "valor": _texto(convertido), "origen": origen.value},
        )
    return True


async def _foto(
    session: AsyncSession,
    unidad: UnidadModel,
    tipo: TipoEvidencia,
    contenido: bytes,
    *,
    por: str,
) -> EvidenciaModel:
    """Toda foto queda como evidencia en el legajo. El tipo real se valida por los bytes."""
    ct = validar_archivo(contenido, get_settings().flota_foto_max_mb * 1024 * 1024)
    ev = EvidenciaModel(
        id=uuid.uuid4(),
        unidad_id=unidad.id,
        tipo=tipo.value,
        content_type=ct,
        tamano=len(contenido),
        contenido=contenido,
        fecha=ahora_utc(),
        subida_por=por,
    )
    session.add(ev)
    await session.flush()
    _legajo(
        session, unidad.id, "foto", f"Foto: {tipo.value.lower()}", por=por, datos={"id": str(ev.id)}
    )
    return ev


async def _siguiente(session: AsyncSession, prefijo: str) -> int:
    """Próximo número del prefijo, atómico (dos altas simultáneas no comparten número)."""
    consulta = (
        insert(CorrelativoModel)
        .values(prefijo=prefijo, ultimo=1)
        .on_conflict_do_update(
            index_elements=[CorrelativoModel.prefijo],
            set_={"ultimo": CorrelativoModel.ultimo + 1},
        )
        .returning(CorrelativoModel.ultimo)
    )
    return int((await session.execute(consulta)).scalar_one())


async def _unidad(session: AsyncSession, id_unidad: uuid.UUID) -> UnidadModel:
    u = await session.get(UnidadModel, id_unidad)
    if u is None:
        raise NoExiste("No existe esa unidad.")
    return u


async def _por_dominio(session: AsyncSession, dominio: str | None) -> UnidadModel | None:
    if not dominio:
        return None
    consulta = select(UnidadModel).where(UnidadModel.dominio == dominio)
    return (await session.execute(consulta)).scalar_one_or_none()


def _nueva_unidad(*, sede: str = "", tipo: str = "OTRO") -> UnidadModel:
    return UnidadModel(
        id=uuid.uuid4(),
        codigo_qr=generar_codigo_qr(),
        codigo=None,
        dominio=None,
        estado=EstadoUnidad.BORRADOR.value,
        tipo=tipo,
        marca="",
        modelo="",
        anio=None,
        color="",
        nro_motor="",
        nro_chasis="",
        titular="",
        sede=sede,
        area_asignada="",
        criticidad="MEDIA",
        tipo_medidor="ODOMETRO",
        padre_id=None,
        foto_principal_id=None,
        creada_en=ahora_utc(),
    )


# --- Alta --------------------------------------------------------------------------------------


@dataclass(slots=True)
class AltaIn:
    clave: str  # idempotencia: un reenvío del mismo formulario no crea otra unidad
    dominio: str = ""
    tipo: str = ""
    sede: str = ""
    datos: dict[str, str] = field(default_factory=dict)  # marca, modelo, año, color, etc.
    lectura: int | None = None
    fotos: list[tuple[TipoEvidencia, bytes]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ResultadoAlta:
    unidad: UnidadModel
    creada: bool  # False = completó una existente (nunca duplica)
    repetido: bool = False


_CAMPOS_ALTA = (
    "marca",
    "modelo",
    "anio",
    "color",
    "nro_motor",
    "nro_chasis",
    "titular",
    "area_asignada",
    "criticidad",
)


async def alta(session: AsyncSession, alcance: Alcance, envio: AltaIn) -> ResultadoAlta:
    """Alta de una unidad como borrador. Nunca duplica: si el dominio ya existe, COMPLETA esa
    unidad (fotos, lectura y datos vacíos). Lo cargado acá queda confirmado a mano."""
    await _exigir_opera(session, alcance)
    por = _firma(alcance.actor)
    clave = envio.clave.strip()[:80]
    if not clave:
        raise FlotaInvalida("Falta la clave del envío.")
    previo = await session.get(AltaIdempotenciaModel, clave)
    if previo is not None:
        return ResultadoAlta(await _unidad(session, previo.unidad_id), creada=False, repetido=True)

    dominio = None
    if envio.dominio.strip():
        dominio = normalizar_dominio(envio.dominio)
        if dominio is None:
            raise FlotaInvalida(
                f"«{envio.dominio.strip()}» no es una patente válida "
                "(por ejemplo, AB123CD o ABC123)."
            )
    datos = {k: v for k, v in envio.datos.items() if k in _CAMPOS_ALTA and str(v).strip()}
    if not dominio and not (datos.get("nro_chasis") or datos.get("nro_motor")):
        raise FlotaInvalida(
            "Cargá la patente. Si la unidad no tiene (una máquina, por ejemplo), cargá el "
            "número de chasis o de motor."
        )
    if envio.lectura is not None and envio.lectura < 0:
        raise FlotaInvalida("La lectura no puede ser negativa.")
    tipo = await codigo_tipo(session, envio.tipo) if envio.tipo.strip() else None
    sede = (
        await nombre_catalogo(session, ClaseCatalogo.SEDE, envio.sede, crear=True)
        if envio.sede.strip()
        else ""
    )
    unidad = await _por_dominio(session, dominio)
    creada = unidad is None
    if unidad is None:
        unidad = _nueva_unidad(sede=sede, tipo=tipo or "OTRO")
        session.add(unidad)
        await session.flush()
        _legajo(session, unidad.id, "alta", "Alta (borrador)", por=por)
    else:
        _legajo(session, unidad.id, "completado", "Completada desde el alta", por=por)

    manual = {"origen": OrigenDato.MANUAL, "confianza": 100, "confirmado": True, "por": por}
    if dominio:
        await aplicar(session, unidad, "dominio", dominio, **manual)  # type: ignore[arg-type]
    if tipo and tipo != "OTRO":
        await aplicar(session, unidad, "tipo", tipo, **manual)  # type: ignore[arg-type]
    if sede:
        await aplicar(session, unidad, "sede", sede, **manual)  # type: ignore[arg-type]
    for campo, valor in datos.items():
        # En una unidad existente solo completa lo vacío: no pisa lo que ya estaba.
        if creada or campo_vacio(campo, getattr(unidad, campo)):
            await aplicar(session, unidad, campo, valor, **manual)  # type: ignore[arg-type]

    tablero: EvidenciaModel | None = None
    for tipo_foto, contenido in envio.fotos:
        ev = await _foto(session, unidad, tipo_foto, contenido, por=por)
        if tipo_foto is TipoEvidencia.TABLERO:
            tablero = ev
        if tipo_foto is TipoEvidencia.GENERAL or (
            tipo_foto is TipoEvidencia.PATENTE and unidad.foto_principal_id is None
        ):
            unidad.foto_principal_id = ev.id
    if envio.lectura is not None:
        _nueva_lectura(session, unidad, envio.lectura, tablero, por)

    session.add(AltaIdempotenciaModel(clave=clave, unidad_id=unidad.id, creada_en=ahora_utc()))
    if creada and dominio:
        await _enriquecer(session, unidad, await configuracion(session))
    _evento(
        session,
        alcance.actor,
        "flota.alta" if creada else "flota.alta.completada",
        "unidad",
        str(unidad.id),
        {"dominio": unidad.dominio, "fotos": len(envio.fotos)},
    )
    await session.commit()
    return ResultadoAlta(unidad, creada)


def _nueva_lectura(
    session: AsyncSession,
    unidad: UnidadModel,
    valor: int,
    evidencia: EvidenciaModel | None,
    por: str,
) -> LecturaModel:
    lectura = LecturaModel(
        id=uuid.uuid4(),
        unidad_id=unidad.id,
        fecha=ahora_utc(),
        valor=valor,
        medidor=unidad.tipo_medidor,
        origen="foto" if evidencia else "manual",
        evidencia_id=evidencia.id if evidencia else None,
        registrado_por=por,
    )
    session.add(lectura)
    unidades = {"ODOMETRO": "km", "HOROMETRO": "horas"}.get(unidad.tipo_medidor, "")
    _legajo(session, unidad.id, "lectura", f"Lectura: {valor} {unidades}".strip(), por=por)
    return lectura


# --- Póliza del seguro (enriquecimiento) -------------------------------------------------------


async def _enriquecer(
    session: AsyncSession, unidad: UnidadModel, cfg: ConfiguracionModel
) -> list[str]:
    """Completa con el listado de la póliza lo que falta (nunca pisa lo confirmado) y agrega el
    seguro si no hay uno igual o más nuevo. Devuelve qué completó."""
    if not cfg.fuente_seguro or not unidad.dominio:
        return []
    item = await session.get(PolizaItemModel, unidad.dominio)
    if item is None:
        return []
    completado: list[str] = []
    for campo, valor in (("marca", item.marca), ("modelo", item.modelo), ("anio", item.anio)):
        if valor in (None, ""):
            continue
        try:
            if await aplicar(
                session,
                unidad,
                campo,
                valor,
                origen=OrigenDato.FUENTE_EXTERNA,
                confianza=CONFIANZA_FUENTE,
                por="Póliza del seguro",
            ):
                completado.append(campo)
        except FlotaInvalida:
            continue
    consulta = select(DocumentoModel.fecha_vencimiento).where(
        DocumentoModel.unidad_id == unidad.id, DocumentoModel.tipo == TipoDocumento.SEGURO.value
    )
    existentes = list((await session.execute(consulta)).scalars().all())
    vence = item.vigencia_hasta
    if not any((v or date.min) >= (vence or date.min) for v in existentes):
        session.add(
            DocumentoModel(
                id=uuid.uuid4(),
                unidad_id=unidad.id,
                tipo=TipoDocumento.SEGURO.value,
                emisor=item.aseguradora,
                referencia=item.poliza,
                fecha_vencimiento=vence,
                evidencia_id=None,
                origen=OrigenDato.FUENTE_EXTERNA.value,
                creado_en=ahora_utc(),
                creado_por="Póliza del seguro",
            )
        )
        completado.append("seguro")
    if completado:
        _legajo(
            session,
            unidad.id,
            "enriquecimiento",
            "Completado con la póliza del seguro: " + ", ".join(completado),
            por="Póliza del seguro",
        )
    return completado


# --- Consultas ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FiltrosPadron:
    sede: str = ""
    tipo: str = ""
    area: str = ""
    estado: str = ""
    semaforo: str = ""
    q: str = ""  # dominio o código


@dataclass(frozen=True, slots=True)
class FilaPadron:
    unidad: UnidadModel
    resumen: Resumen
    ultima_lectura: LecturaModel | None


def _docs(modelos: Sequence[DocumentoModel]) -> list[Documento]:
    return [Documento(str(d.id), TipoDocumento(d.tipo), d.fecha_vencimiento) for d in modelos]


def _resumen(cfg: ConfiguracionModel, docs: Sequence[DocumentoModel], hoy: date) -> Resumen:
    return resumir(_docs(docs), hoy=hoy, dias_aviso=dict(cfg.dias_aviso), criticos=_criticos(cfg))


async def padron(
    session: AsyncSession, alcance: Alcance, filtros: FiltrosPadron
) -> list[FilaPadron]:
    a = await _exigir_ve(session, alcance)
    hoy = _hoy()
    consulta = select(UnidadModel).order_by(UnidadModel.codigo.nulls_last(), UnidadModel.dominio)
    if filtros.sede:
        consulta = consulta.where(UnidadModel.sede == filtros.sede)
    if filtros.tipo:
        consulta = consulta.where(UnidadModel.tipo == filtros.tipo)
    if filtros.area:
        consulta = consulta.where(UnidadModel.area_asignada == filtros.area)
    if filtros.estado:
        consulta = consulta.where(UnidadModel.estado == filtros.estado)
    unidades = list((await session.execute(consulta)).scalars().all())
    docs: dict[uuid.UUID, list[DocumentoModel]] = {}
    for d in (await session.execute(select(DocumentoModel))).scalars().all():
        docs.setdefault(d.unidad_id, []).append(d)
    ultimas: dict[uuid.UUID, LecturaModel] = {}
    sub = (
        select(LecturaModel)
        .distinct(LecturaModel.unidad_id)
        .order_by(LecturaModel.unidad_id, LecturaModel.fecha.desc())
    )
    for lec in (await session.execute(sub)).scalars().all():
        ultimas[lec.unidad_id] = lec
    q = filtros.q.strip().upper().replace(" ", "").replace("-", "")
    filas: list[FilaPadron] = []
    for u in unidades:
        if q and q not in (u.dominio or "") and q not in (u.codigo or "").replace("-", ""):
            continue
        r = _resumen(a.config, docs.get(u.id, []), hoy)
        if filtros.semaforo and r.semaforo != filtros.semaforo:
            continue
        filas.append(FilaPadron(u, r, ultimas.get(u.id)))
    return filas


async def borradores(
    session: AsyncSession, alcance: Alcance
) -> list[tuple[UnidadModel, dict[str, ProcedenciaModel], int]]:
    await _exigir_ve(session, alcance)
    consulta = (
        select(UnidadModel)
        .where(UnidadModel.estado == EstadoUnidad.BORRADOR.value)
        .order_by(UnidadModel.creada_en)
    )
    salida = []
    for u in (await session.execute(consulta)).scalars().all():
        fotos = await session.execute(select(func.count()).where(EvidenciaModel.unidad_id == u.id))
        salida.append((u, await _procedencias(session, u.id), int(fotos.scalar_one())))
    return salida


@dataclass(slots=True)
class Ficha:
    unidad: UnidadModel
    resumen: Resumen
    procedencias: dict[str, ProcedenciaModel]
    documentos: list[DocumentoModel]
    lecturas: list[LecturaModel]
    evidencias: list[EvidenciaModel]
    legajo: list[LegajoModel]
    asignaciones: list[AsignacionModel]
    padre: UnidadModel | None
    hijos: list[UnidadModel]
    pedidos: list[PedidoModel]


async def ficha(session: AsyncSession, alcance: Alcance, id_unidad: uuid.UUID) -> Ficha:
    a = await _exigir_ve(session, alcance)
    u = await _unidad(session, id_unidad)

    async def todos(modelo: Any, orden: Any) -> list[Any]:
        consulta = select(modelo).where(modelo.unidad_id == u.id).order_by(orden)
        return list((await session.execute(consulta)).scalars().all())

    docs = await todos(DocumentoModel, DocumentoModel.fecha_vencimiento.desc().nulls_last())
    hijos = await session.execute(select(UnidadModel).where(UnidadModel.padre_id == u.id))
    return Ficha(
        unidad=u,
        resumen=_resumen(a.config, docs, _hoy()),
        procedencias=await _procedencias(session, u.id),
        documentos=docs,
        lecturas=await todos(LecturaModel, LecturaModel.fecha.desc()),
        evidencias=await todos(EvidenciaModel, EvidenciaModel.fecha.desc()),
        legajo=await todos(LegajoModel, LegajoModel.fecha.desc()),
        asignaciones=await todos(AsignacionModel, AsignacionModel.desde.desc()),
        padre=await session.get(UnidadModel, u.padre_id) if u.padre_id else None,
        hijos=list(hijos.scalars().all()),
        pedidos=await todos(PedidoModel, PedidoModel.creado_en.desc()),
    )


async def publica(session: AsyncSession, codigo_qr: str) -> tuple[UnidadModel, str, str]:
    """Lo que abre el QR del parabrisas: la unidad, el nombre del tipo y el teléfono de Flota.
    El QR se puede pegar antes de confirmar la unidad (resuelve borradores); una unidad dada de
    baja ya no se muestra."""
    codigo = (codigo_qr or "").strip().upper()
    if not codigo_qr_valido(codigo):
        raise NoExiste("Vehículo no encontrado.")
    consulta = select(UnidadModel).where(UnidadModel.codigo_qr == codigo)
    u = (await session.execute(consulta)).scalar_one_or_none()
    if u is None or u.estado == EstadoUnidad.BAJA.value:
        raise NoExiste("Vehículo no encontrado.")
    cfg = await configuracion(session)
    return u, (await nombres_tipo(session)).get(u.tipo, "Vehículo"), cfg.telefono_contacto


async def evidencia(
    session: AsyncSession, alcance: Alcance, id_evidencia: uuid.UUID
) -> EvidenciaModel:
    await _exigir_ve(session, alcance)
    consulta = (
        select(EvidenciaModel)
        .where(EvidenciaModel.id == id_evidencia)
        .options()  # el contenido se carga al pedirlo
    )
    ev = (await session.execute(consulta)).scalar_one_or_none()
    if ev is None:
        raise NoExiste("No existe esa foto.")
    await session.refresh(ev, ["contenido"])
    return ev


async def unidades_qr(
    session: AsyncSession, alcance: Alcance, ids: Sequence[uuid.UUID]
) -> list[UnidadModel]:
    await _exigir_ve(session, alcance)
    if not ids:
        return []
    consulta = select(UnidadModel).where(UnidadModel.id.in_(list(ids)[:200]))
    por_id = {u.id: u for u in (await session.execute(consulta)).scalars().all()}
    return [por_id[i] for i in ids if i in por_id]


# --- Gestión del padrón ------------------------------------------------------------------------


async def corregir(
    session: AsyncSession, alcance: Alcance, id_unidad: uuid.UUID, cambios: dict[str, object]
) -> UnidadModel:
    """Corrección manual: queda CONFIRMADA y nada automático la vuelve a pisar."""
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    por = _firma(alcance.actor)
    desconocidos = [c for c in cambios if c not in CAMPOS_UNIDAD]
    if desconocidos:
        raise FlotaInvalida(f"Campo desconocido: {', '.join(desconocidos)}.")
    for campo, valor in cambios.items():
        if campo == "dominio":
            if not str(valor or "").strip():
                raise FlotaInvalida("La patente no se puede borrar; corregila.")
            dominio = str(convertir("dominio", valor))
            otra = await _por_dominio(session, dominio)
            if otra is not None and otra.id != unidad.id:
                raise Repetido(
                    f"La patente {dominio} ya está en el padrón ({otra.codigo or 'borrador'})."
                )
        await aplicar(
            session,
            unidad,
            campo,
            valor,
            origen=OrigenDato.MANUAL,
            confianza=100,
            confirmado=True,
            por=por,
        )
    _evento(
        session,
        alcance.actor,
        "flota.unidad.correccion",
        "unidad",
        str(unidad.id),
        {"campos": sorted(cambios)},
    )
    await session.commit()
    return unidad


@dataclass(frozen=True, slots=True)
class ResultadoConfirmacion:
    id_unidad: uuid.UUID
    ok: bool
    codigo: str | None = None
    error: str = ""


async def confirmar(
    session: AsyncSession, alcance: Alcance, ids: Sequence[uuid.UUID]
) -> list[ResultadoConfirmacion]:
    """Pasa borradores a ACTIVA con su código interno definitivo. Un borrador sin patente (ni
    chasis o motor) no se confirma: se informa y sigue con el resto."""
    await _exigir_opera(session, alcance)
    por = _firma(alcance.actor)
    salida: list[ResultadoConfirmacion] = []
    for id_unidad in ids:
        unidad = await session.get(UnidadModel, id_unidad)
        if unidad is None:
            salida.append(ResultadoConfirmacion(id_unidad, False, error="No existe."))
            continue
        if unidad.estado != EstadoUnidad.BORRADOR.value:
            salida.append(
                ResultadoConfirmacion(id_unidad, False, unidad.codigo, "No es un borrador.")
            )
            continue
        if not unidad.dominio and not (unidad.nro_chasis or unidad.nro_motor):
            salida.append(
                ResultadoConfirmacion(
                    id_unidad, False, error="Falta la patente (o el chasis o motor si no tiene)."
                )
            )
            continue
        prefijo = prefijo_codigo(
            await _sigla_de(session, ClaseCatalogo.SEDE, unidad.sede),
            await _sigla_de(session, ClaseCatalogo.TIPO, unidad.tipo),
        )
        unidad.codigo = codigo_interno(prefijo, await _siguiente(session, prefijo))
        unidad.estado = EstadoUnidad.ACTIVA.value
        # Confirmar = una persona validó lo que ve: todos los datos quedan confirmados y una
        # planilla posterior ya no los pisa (solo completa lo que falte).
        for proc in (await _procedencias(session, unidad.id)).values():
            proc.confirmado = True
        _legajo(session, unidad.id, "confirmacion", f"Confirmada como {unidad.codigo}", por=por)
        _evento(
            session,
            alcance.actor,
            "flota.unidad.confirmacion",
            "unidad",
            str(unidad.id),
            {"codigo": unidad.codigo},
        )
        salida.append(ResultadoConfirmacion(id_unidad, True, unidad.codigo))
    await session.commit()
    return salida


async def cambiar_estado(
    session: AsyncSession, alcance: Alcance, id_unidad: uuid.UUID, estado: EstadoUnidad, motivo: str
) -> UnidadModel:
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    if estado is EstadoUnidad.BORRADOR or unidad.estado == EstadoUnidad.BORRADOR.value:
        raise FlotaInvalida("Un borrador se confirma; no se cambia de estado a mano.")
    if unidad.estado == estado.value:
        raise FlotaInvalida("La unidad ya está en ese estado.")
    motivo = " ".join((motivo or "").split())
    if len(motivo) < 5:
        raise FlotaInvalida("Explicá el motivo del cambio de estado.")
    anterior = unidad.estado
    unidad.estado = estado.value
    _legajo(
        session,
        unidad.id,
        "estado",
        f"Estado: {anterior} → {estado.value}. {motivo}",
        por=_firma(alcance.actor),
    )
    _evento(
        session,
        alcance.actor,
        "flota.unidad.estado",
        "unidad",
        str(unidad.id),
        {"anterior": anterior, "nuevo": estado.value, "motivo": motivo},
    )
    await session.commit()
    return unidad


async def asignar_padre(
    session: AsyncSession, alcance: Alcance, id_unidad: uuid.UUID, id_padre: uuid.UUID | None
) -> UnidadModel:
    """Una unidad puede colgar de otra (un acoplado de su camión, por ejemplo)."""
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    if id_padre is not None:
        padre = await _unidad(session, id_padre)
        if padre.id == unidad.id or padre.padre_id == unidad.id:
            raise FlotaInvalida(
                "Una unidad no puede colgar de sí misma ni de una que cuelga de ella."
            )
        detalle = f"Cuelga de {padre.codigo or padre.dominio or 'una unidad sin confirmar'}"
    else:
        detalle = "Ya no cuelga de otra unidad"
    unidad.padre_id = id_padre
    _legajo(session, unidad.id, "jerarquia", detalle, por=_firma(alcance.actor))
    _evento(
        session,
        alcance.actor,
        "flota.unidad.jerarquia",
        "unidad",
        str(unidad.id),
        {"padre": str(id_padre) if id_padre else None},
    )
    await session.commit()
    return unidad


async def agregar_documento(
    session: AsyncSession,
    alcance: Alcance,
    id_unidad: uuid.UUID,
    *,
    tipo: TipoDocumento,
    emisor: str,
    referencia: str,
    vencimiento: date | None,
    archivo: bytes | None,
) -> DocumentoModel:
    """Un documento nuevo no borra el anterior: el que manda es el de vencimiento más lejano."""
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    por = _firma(alcance.actor)
    ev = (
        await _foto(session, unidad, TipoEvidencia.DOCUMENTO, archivo, por=por) if archivo else None
    )
    doc = DocumentoModel(
        id=uuid.uuid4(),
        unidad_id=unidad.id,
        tipo=tipo.value,
        emisor=" ".join(emisor.split())[:120],
        referencia=" ".join(referencia.split())[:120],
        fecha_vencimiento=vencimiento,
        evidencia_id=ev.id if ev else None,
        origen=OrigenDato.MANUAL.value,
        creado_en=ahora_utc(),
        creado_por=por,
    )
    session.add(doc)
    venc = vencimiento.strftime("%d/%m/%Y") if vencimiento else "sin fecha"
    _legajo(session, unidad.id, "documento", f"{tipo.value}: vence {venc}", por=por)
    _evento(
        session,
        alcance.actor,
        "flota.documento",
        "unidad",
        str(unidad.id),
        {"tipo": tipo.value, "vencimiento": vencimiento.isoformat() if vencimiento else None},
    )
    await session.commit()
    return doc


async def agregar_lectura(
    session: AsyncSession, alcance: Alcance, id_unidad: uuid.UUID, valor: int, foto: bytes | None
) -> LecturaModel:
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    if valor < 0:
        raise FlotaInvalida("La lectura no puede ser negativa.")
    por = _firma(alcance.actor)
    ev = await _foto(session, unidad, TipoEvidencia.TABLERO, foto, por=por) if foto else None
    lectura = _nueva_lectura(session, unidad, valor, ev, por)
    _evento(session, alcance.actor, "flota.lectura", "unidad", str(unidad.id), {"valor": valor})
    await session.commit()
    return lectura


async def agregar_foto(
    session: AsyncSession,
    alcance: Alcance,
    id_unidad: uuid.UUID,
    tipo: TipoEvidencia,
    contenido: bytes,
    principal: bool,
) -> EvidenciaModel:
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    ev = await _foto(session, unidad, tipo, contenido, por=_firma(alcance.actor))
    if (principal or unidad.foto_principal_id is None) and ev.content_type.startswith("image/"):
        unidad.foto_principal_id = ev.id
    _evento(session, alcance.actor, "flota.foto", "unidad", str(unidad.id), {"tipo": tipo.value})
    await session.commit()
    return ev


async def asignar_chofer(
    session: AsyncSession, alcance: Alcance, id_unidad: uuid.UUID, nombre: str, telefono: str
) -> AsignacionModel:
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    nom, tel = telefono_chofer(nombre, telefono)
    a = AsignacionModel(
        id=uuid.uuid4(), unidad_id=unidad.id, nombre=nom, telefono=tel, desde=_hoy(), hasta=None
    )
    session.add(a)
    _legajo(session, unidad.id, "chofer", f"Chofer asignado: {nom}", por=_firma(alcance.actor))
    # El teléfono no va al registro de eventos (dato personal).
    _evento(session, alcance.actor, "flota.chofer.alta", "unidad", str(unidad.id), {"nombre": nom})
    await session.commit()
    return a


async def quitar_chofer(
    session: AsyncSession, alcance: Alcance, id_unidad: uuid.UUID, id_asignacion: uuid.UUID
) -> None:
    """Cierra la asignación con la fecha de hoy del municipio. No se borra: queda en el
    historial."""
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    a = await session.get(AsignacionModel, id_asignacion)
    if a is None or a.unidad_id != unidad.id:
        raise NoExiste("Esa asignación no es de esta unidad.")
    if a.hasta is not None:
        raise FlotaInvalida("Ese chofer ya no estaba asignado.")
    a.hasta = _hoy()
    _legajo(session, unidad.id, "chofer", f"Chofer quitado: {a.nombre}", por=_firma(alcance.actor))
    _evento(
        session, alcance.actor, "flota.chofer.baja", "unidad", str(unidad.id), {"nombre": a.nombre}
    )
    await session.commit()


# --- Importaciones -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaResultado:
    fila: int  # número de fila en la planilla (encabezado = 1)
    ok: bool
    accion: str = ""  # creada | completada | importada
    dominio: str | None = None
    error: str = ""


_IMPORTABLES = (
    "tipo",
    "marca",
    "modelo",
    "anio",
    "color",
    "nro_motor",
    "nro_chasis",
    "sede",
    "area_asignada",
    "criticidad",
)


async def importar_patrimonial(
    session: AsyncSession, alcance: Alcance, filas: list[dict[str, str]], *, confirmar: bool
) -> list[FilaResultado]:
    """Padrón patrimonial: crea borradores o completa los existentes por patente. Las filas
    inválidas se informan con su número y motivo, sin abortar el resto. Sin `confirmar` es una
    vista previa (no guarda nada)."""
    await _exigir_opera(session, alcance)
    por = _firma(alcance.actor)
    cfg = await configuracion(session)
    salida: list[FilaResultado] = []
    vistos: set[str] = set()
    for n, datos in enumerate(filas, start=2):
        crudo = str(datos.get("dominio") or "").strip()
        dominio = normalizar_dominio(crudo) if crudo else None
        if crudo and dominio is None:
            salida.append(FilaResultado(n, False, error=f"Patente inválida: «{crudo}»."))
            continue
        if not dominio and not (datos.get("nro_chasis") or datos.get("nro_motor")):
            salida.append(
                FilaResultado(n, False, error="Sin patente ni chasis o motor: no se identifica.")
            )
            continue
        if dominio and dominio in vistos:
            salida.append(FilaResultado(n, False, dominio=dominio, error="Patente repetida."))
            continue
        limpios: dict[str, object] = {}
        error = ""
        for campo in _IMPORTABLES:
            valor = datos.get(campo)
            if valor in (None, ""):
                continue
            try:
                limpios[campo] = await normalizar(session, campo, valor, crear=False)
            except FlotaInvalida as e:
                error = str(e)
                break
        if error:
            salida.append(FilaResultado(n, False, dominio=dominio, error=error))
            continue
        if dominio:
            vistos.add(dominio)
        existente = await _por_dominio(session, dominio)
        if confirmar:
            await _aplicar_fila(session, existente, dominio, limpios, datos, por, cfg)
        salida.append(
            FilaResultado(n, True, accion="completada" if existente else "creada", dominio=dominio)
        )
    if confirmar:
        _evento(
            session,
            alcance.actor,
            "flota.importacion.patrimonial",
            "unidad",
            "importacion",
            {
                "filas": len(filas),
                "creadas": sum(1 for r in salida if r.accion == "creada"),
                "completadas": sum(1 for r in salida if r.accion == "completada"),
                "con_error": sum(1 for r in salida if not r.ok),
            },
        )
        await session.commit()
    else:
        await session.rollback()  # la vista previa no deja nada (ni sedes nuevas)
    return salida


async def _aplicar_fila(
    session: AsyncSession,
    existente: UnidadModel | None,
    dominio: str | None,
    limpios: dict[str, object],
    datos: dict[str, str],
    por: str,
    cfg: ConfiguracionModel,
) -> None:
    unidad = existente
    if unidad is None:
        unidad = _nueva_unidad()
        session.add(unidad)
        await session.flush()
        patrimonio = str(datos.get("codigo_patrimonial") or "").strip()[:60]
        detalle = "Alta por importación patrimonial" + (
            f" (n.º {patrimonio})" if patrimonio else ""
        )
        _legajo(session, unidad.id, "alta", detalle, por=por)
    importacion = {"origen": OrigenDato.IMPORTACION, "confianza": CONFIANZA_IMPORTACION, "por": por}
    if dominio:
        await aplicar(session, unidad, "dominio", dominio, **importacion)  # type: ignore[arg-type]
    for campo, valor in limpios.items():
        await aplicar(session, unidad, campo, valor, **importacion)  # type: ignore[arg-type]
    if existente is None and dominio:
        await _enriquecer(session, unidad, cfg)


async def importar_poliza(
    session: AsyncSession, alcance: Alcance, filas: list[dict[str, str]], *, confirmar: bool
) -> tuple[list[FilaResultado], int]:
    """Listado de la póliza flota de la aseguradora: al confirmar reemplaza el listado vigente y
    completa el seguro (y marca, modelo y año vacíos) de las unidades que ya están en el padrón.
    Devuelve las filas y cuántas unidades se completaron."""
    await _exigir_opera(session, alcance)
    salida: list[FilaResultado] = []
    items: dict[str, PolizaItemModel] = {}
    for n, datos in enumerate(filas, start=2):
        dominio = normalizar_dominio(str(datos.get("dominio") or ""))
        if dominio is None:
            salida.append(
                FilaResultado(n, False, error=f"Patente inválida: «{datos.get('dominio', '')}».")
            )
            continue
        try:
            vigencia = fecha(datos.get("vigencia_hasta"))
            anio_crudo = str(datos.get("anio") or "").strip()
            anio = int(float(anio_crudo)) if anio_crudo else None
        except ValueError as e:
            salida.append(FilaResultado(n, False, dominio=dominio, error=str(e)))
            continue
        items[dominio] = PolizaItemModel(
            dominio=dominio,
            aseguradora=str(datos.get("aseguradora") or "").strip()[:120],
            poliza=str(datos.get("poliza") or "").strip()[:120],
            vigencia_hasta=vigencia,
            marca=str(datos.get("marca") or "").strip()[:120],
            modelo=str(datos.get("modelo") or "").strip()[:120],
            anio=anio if anio and 1900 <= anio <= 2100 else None,
        )
        salida.append(FilaResultado(n, True, accion="importada", dominio=dominio))
    completadas = 0
    if confirmar:
        await session.execute(delete(PolizaItemModel))
        session.add_all(items.values())
        await session.flush()
        cfg = await configuracion(session)
        consulta = select(UnidadModel).where(UnidadModel.dominio.in_(list(items)))
        for u in (await session.execute(consulta)).scalars().all():
            if await _enriquecer(session, u, cfg):
                completadas += 1
        _evento(
            session,
            alcance.actor,
            "flota.importacion.poliza",
            "poliza",
            "importacion",
            {"items": len(items), "unidades_completadas": completadas},
        )
        await session.commit()
    return salida, completadas


async def items_poliza(session: AsyncSession) -> int:
    return int(
        (await session.execute(select(func.count()).select_from(PolizaItemModel))).scalar_one()
    )


# --- Pedidos de mantenimiento ------------------------------------------------------------------


async def pedidos(
    session: AsyncSession, alcance: Alcance, estado: EstadoPedido | None
) -> list[tuple[PedidoModel, UnidadModel]]:
    await _exigir_ve(session, alcance)
    consulta = (
        select(PedidoModel, UnidadModel)
        .join(UnidadModel, UnidadModel.id == PedidoModel.unidad_id)
        .order_by(PedidoModel.creado_en.desc())
    )
    if estado is not None:
        consulta = consulta.where(PedidoModel.estado == estado.value)
    return list((await session.execute(consulta)).tuples().all())


async def crear_pedido(
    session: AsyncSession,
    alcance: Alcance,
    id_unidad: uuid.UUID,
    *,
    descripcion: str,
    prioridad: Prioridad | None,
    reportado_por: str,
    foto: bytes | None,
) -> PedidoModel:
    """Pedido de mantenimiento cargado desde 1908 (origen WEB). La prioridad, si no se elige,
    arranca con la criticidad de la unidad."""
    await _exigir_opera(session, alcance)
    unidad = await _unidad(session, id_unidad)
    texto = " ".join((descripcion or "").split())
    if len(texto) < 5:
        raise FlotaInvalida("Describí qué le pasa a la unidad.")
    por = _firma(alcance.actor)
    ev = await _foto(session, unidad, TipoEvidencia.FALLA, foto, por=por) if foto else None
    numero = numero_pedido(await _siguiente(session, "S-"))
    pedido = PedidoModel(
        id=uuid.uuid4(),
        numero=numero,
        unidad_id=unidad.id,
        descripcion=texto[:2000],
        origen=OrigenPedido.WEB.value,
        prioridad=(prioridad or prioridad_sugerida(unidad.criticidad)).value,
        estado=EstadoPedido.NUEVA.value,
        reportado_por=(" ".join(reportado_por.split()) or por)[:120],
        telefono="",
        evidencias=[str(ev.id)] if ev else [],
        creado_en=ahora_utc(),
        actualizado_en=None,
        actualizado_por="",
    )
    session.add(pedido)
    _legajo(
        session, unidad.id, "pedido", f"Pedido de mantenimiento {numero}: {texto[:200]}", por=por
    )
    _evento(
        session, alcance.actor, "flota.pedido.alta", "pedido", str(pedido.id), {"numero": numero}
    )
    await session.commit()
    return pedido


async def actualizar_pedido(
    session: AsyncSession,
    alcance: Alcance,
    id_pedido: uuid.UUID,
    *,
    estado: EstadoPedido | None,
    prioridad: Prioridad | None,
) -> tuple[PedidoModel, UnidadModel]:
    await _exigir_opera(session, alcance)
    pedido = await session.get(PedidoModel, id_pedido)
    if pedido is None:
        raise NoExiste("No existe ese pedido.")
    cambios: dict[str, Any] = {}
    if estado is not None and estado.value != pedido.estado:
        cambios["estado"] = [pedido.estado, estado.value]
        pedido.estado = estado.value
    if prioridad is not None and prioridad.value != pedido.prioridad:
        cambios["prioridad"] = [pedido.prioridad, prioridad.value]
        pedido.prioridad = prioridad.value
    if not cambios:
        raise FlotaInvalida("No hay cambios para guardar.")
    pedido.actualizado_en = ahora_utc()
    pedido.actualizado_por = _firma(alcance.actor)
    detalle = ", ".join(f"{k}: {a} → {b}" for k, (a, b) in cambios.items())
    _legajo(
        session,
        pedido.unidad_id,
        "pedido",
        f"Pedido {pedido.numero}: {detalle}",
        por=pedido.actualizado_por,
    )
    _evento(session, alcance.actor, "flota.pedido.cambio", "pedido", str(pedido.id), cambios)
    await session.commit()
    return pedido, await _unidad(session, pedido.unidad_id)
