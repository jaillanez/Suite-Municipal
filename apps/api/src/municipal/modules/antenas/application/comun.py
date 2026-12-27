"""Quién puede qué en Antenas, y la configuración.

Entran tres clases de personas: la oficina del municipio que se elige en Configuración, las oficinas
que consultan (Rentas entre ellas) y la empresa que inspecciona. La empresa solo ve este módulo, y
lo que puede hacer se elige en Configuración.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.antenas.domain.reglas import (
    ANUALES,
    AntenaInvalida,
    Criterios,
    SistemaInteres,
)
from municipal.modules.antenas.infrastructure.models import (
    ConfiguracionModel,
    ControlModel,
    DocumentoModel,
    NumeradorModel,
)
from municipal.modules.expedientes.application.servicio import alcance_de
from municipal.modules.expedientes.infrastructure.models import OficinaModel
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.modules.rentas.infrastructure.models import (
    ConfiguracionModel as ConfiguracionRentasModel,
)
from municipal.shared.domain.tiempo import ahora_utc


class NoExiste(Exception):
    pass


class SinPermisoAntenas(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Acceso:
    actor: Actor
    config: ConfiguracionModel
    admin: bool
    municipio: bool  # la oficina que opera
    consulta: bool
    empresa: bool
    oficina: str = ""  # la que se ocupa: Rentas, salvo que se elija otra

    @property
    def ve(self) -> bool:
        return self.municipio or self.consulta or self.empresa

    def _puede(self, permitido_a_la_empresa: bool) -> bool:
        return self.municipio or (self.empresa and permitido_a_la_empresa)

    @property
    def carga(self) -> bool:
        return self._puede(self.config.empresa_carga)

    @property
    def carga_existentes(self) -> bool:
        return self._puede(self.config.empresa_carga_existentes)

    @property
    def inspecciona(self) -> bool:
        return self._puede(self.config.empresa_inspecciona)

    @property
    def emite(self) -> bool:
        return self._puede(self.config.empresa_emite)

    @property
    def planes(self) -> bool:
        return self._puede(self.config.empresa_planes)

    @property
    def deuda(self) -> bool:
        return self._puede(self.config.empresa_deuda)

    @property
    def habilita(self) -> bool:
        return self._puede(self.config.empresa_habilita)

    @property
    def anula(self) -> bool:
        return self._puede(self.config.empresa_anula)


async def acceso(session: AsyncSession, actor: Actor) -> Acceso:
    cfg = await session.get(ConfiguracionModel, 1)
    rentas = await session.get(ConfiguracionRentasModel, 1)
    if cfg is None or rentas is None:  # las migraciones siembran las filas
        raise NoExiste("Falta la configuración de Antenas.")
    empresa = actor.puede(Permiso.OPERAR_ANTENAS)
    if not actor.puede(Permiso.INGRESAR):
        # De afuera: aunque su correo figure en una oficina, no vale como integrante.
        return Acceso(actor, cfg, False, False, False, empresa)
    admin = actor.puede(Permiso.CONFIGURAR)
    oficinas = (await alcance_de(session, actor)).oficinas
    # Antenas es de Rentas, salvo que se elija otra oficina.
    a_cargo = cfg.oficina or rentas.oficina_rentas
    municipio = admin or bool(a_cargo and a_cargo in oficinas)
    consultan = {rentas.oficina_rentas, *cfg.oficinas_consulta} - {""}
    return Acceso(actor, cfg, admin, municipio, bool(consultan & oficinas), empresa, a_cargo)


async def exigir_ver(session: AsyncSession, actor: Actor) -> Acceso:
    a = await acceso(session, actor)
    if not a.ve:
        raise SinPermisoAntenas("Tu oficina no trabaja con las antenas.")
    return a


def exigir(permitido: bool, que: str) -> None:
    if not permitido:
        raise SinPermisoAntenas(f"No tenés permiso para {que}.")


def evento(
    session: AsyncSession,
    actor: Actor,
    accion: str,
    entidad: str,
    clave: Any,
    datos: dict[str, Any],
) -> None:
    _evento(session, actor, f"antenas.{accion}", entidad, str(clave), datos)


def texto(valor: str, que: str, maximo: int, *, minimo: int = 0) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) < minimo:
        raise AntenaInvalida(f"Completá {que}.")
    if len(limpio) > maximo:
        raise AntenaInvalida(f"Lo escrito en {que} es demasiado largo (hasta {maximo} letras).")
    return limpio


async def siguiente(session: AsyncSession, clave: str) -> int:
    consulta = (
        insert(NumeradorModel)
        .values(clave=clave, ultimo=1)
        .on_conflict_do_update(index_elements=["clave"], set_={"ultimo": NumeradorModel.ultimo + 1})
        .returning(NumeradorModel.ultimo)
    )
    return int((await session.execute(consulta)).scalar_one())


def criterios(cfg: ConfiguracionModel) -> Criterios:
    return Criterios(cfg.altura_corte, cfg.torre_azotea, cfg.azotea_vivienda)


# --- Configuración -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Renglon:
    """Un papel o un punto de control. Sin `id`: es nuevo."""

    id: uuid.UUID | None
    texto: str
    activo: bool
    obligatorio: bool = True


async def documentos(session: AsyncSession, *, todos: bool = False) -> list[DocumentoModel]:
    q = select(DocumentoModel).order_by(DocumentoModel.orden)
    if not todos:
        q = q.where(DocumentoModel.activo)
    return list((await session.scalars(q)).all())


async def controles(session: AsyncSession, *, todos: bool = False) -> list[ControlModel]:
    q = select(ControlModel).order_by(ControlModel.orden)
    if not todos:
        q = q.where(ControlModel.activo)
    return list((await session.scalars(q)).all())


async def oficinas(session: AsyncSession) -> list[OficinaModel]:
    q = select(OficinaModel).where(OficinaModel.activa).order_by(OficinaModel.nombre)
    return list((await session.scalars(q)).all())


_ENTRE = {
    "dias_boleta": ("Los días para pagar una boleta", 1, 180),
    "dias_boleta_vencida": ("Los días para pagar una boleta con mora", 1, 60),
    "cuotas_maximas": ("La cantidad máxima de cuotas", 1, 24),
    "dias_primera_cuota": ("Los días hasta la primera cuota", 0, 90),
    "dias_subsanar": ("Los días para corregir lo observado", 1, 365),
}


def _validar_configuracion(d: dict[str, Any]) -> None:
    for campo, (nombre, minimo, maximo) in _ENTRE.items():
        if not minimo <= d[campo] <= maximo:
            raise AntenaInvalida(f"{nombre}: va de {minimo} a {maximo}.")
    try:
        date(2027, d["vence_mes"], d["vence_dia"])  # un año sin 29 de febrero
    except ValueError as exc:
        raise AntenaInvalida("El vencimiento anual: ese día no existe.") from exc
    if not Decimal(0) < d["altura_corte"] <= Decimal(500):
        raise AntenaInvalida("La altura que separa los importes en azotea va de 0 a 500 metros.")
    for campo in ("torre_azotea", "azotea_vivienda"):
        if d[campo] and d[campo] not in ANUALES:
            raise AntenaInvalida("Elegí uno de los importes de la lista.")
    if d["sistema_interes"] not in set(SistemaInteres):
        raise AntenaInvalida("Elegí cómo se calcula el interés de los planes.")


async def guardar_configuracion(
    session: AsyncSession,
    actor: Actor,
    datos: dict[str, Any],
    papeles: Sequence[Renglon],
    puntos: Sequence[Renglon],
) -> None:
    a = await acceso(session, actor)
    exigir(a.municipio, "cambiar la configuración de Antenas")
    cfg = a.config
    d = dict(datos)
    d["empresa"] = texto(d["empresa"], "el nombre de la empresa", 120, minimo=3)
    d["oficinas_consulta"] = sorted(set(d["oficinas_consulta"]))
    _validar_configuracion(d)
    if (d["oficina"], d["oficinas_consulta"]) != (cfg.oficina, sorted(cfg.oficinas_consulta)):
        exigir(a.admin, "elegir las oficinas: lo hace un administrador")
        existentes = {o.codigo for o in await oficinas(session)} | {cfg.oficina}
        if ({d["oficina"], *d["oficinas_consulta"]} - {""}) - existentes:
            raise AntenaInvalida("Esa oficina no existe o no está activa.")
    cambios = {k: [str(getattr(cfg, k)), str(v)] for k, v in d.items() if getattr(cfg, k) != v}
    for k, v in d.items():
        setattr(cfg, k, v)
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(actor)

    await _guardar_papeles(session, papeles)
    await _guardar_puntos(session, puntos)
    evento(session, actor, "configuracion_guardada", "configuracion", 1, {"cambios": cambios})
    await session.commit()


async def _guardar_papeles(session: AsyncSession, renglones: Sequence[Renglon]) -> None:
    hay = {x.id: x for x in await documentos(session, todos=True)}
    for orden, r in enumerate(renglones, start=1):
        nombre = texto(r.texto, "el nombre del papel", 200, minimo=3)
        if r.id is None:
            session.add(
                DocumentoModel(
                    id=uuid.uuid4(),
                    nombre=nombre,
                    obligatorio=r.obligatorio,
                    activo=r.activo,
                    orden=orden,
                )
            )
        elif (x := hay.get(r.id)) is None:
            raise NoExiste("Uno de los papeles ya no existe. Recargá la pantalla.")
        else:
            x.nombre, x.obligatorio, x.activo, x.orden = nombre, r.obligatorio, r.activo, orden


async def _guardar_puntos(session: AsyncSession, renglones: Sequence[Renglon]) -> None:
    if not any(r.activo for r in renglones):
        raise AntenaInvalida("Dejá al menos un punto para controlar en la inspección.")
    hay = {x.id: x for x in await controles(session, todos=True)}
    for orden, r in enumerate(renglones, start=1):
        punto = texto(r.texto, "el punto de control", 200, minimo=3)
        if r.id is None:
            session.add(ControlModel(id=uuid.uuid4(), texto=punto, activo=r.activo, orden=orden))
        elif (x := hay.get(r.id)) is None:
            raise NoExiste("Uno de los puntos de control ya no existe. Recargá la pantalla.")
        else:
            x.texto, x.activo, x.orden = punto, r.activo, orden
