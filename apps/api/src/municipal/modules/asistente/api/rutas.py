"""API del asistente del expediente: circuito, próximo paso y borradores con IA.

Los permisos se controlan en los servicios de cada módulo (el expediente tiene que ser visible);
acá solo se traducen sus errores.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.asistente.application import asistente, circuito
from municipal.modules.asistente.domain.reglas import (
    AsistenteInvalido,
    AsistenteNoDisponible,
    Tipo,
)
from municipal.modules.asistente.infrastructure.models import ModeloTextoModel, SugerenciaModel
from municipal.modules.asistente.infrastructure.proveedor_ia import (
    ProveedorCompatibleOpenAI,
    ProveedorIA,
)
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.documento import a_html, leer_html
from municipal.modules.identidad.api.deps import ActorDep
from municipal.modules.identidad.domain.actor import Permiso
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/asistente", tags=["asistente"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]


def proveedor_ia() -> ProveedorIA:
    """El servicio de IA sale de la configuración del servidor (las pruebas lo reemplazan)."""
    s = get_settings()
    return ProveedorCompatibleOpenAI(
        api_key=s.ia_api_key.get_secret_value(),
        base_url=s.ia_base_url,
        modelo=s.ia_modelo,
        timeout_segundos=s.ia_timeout_segundos,
    )


ProveedorDep = Annotated[ProveedorIA, Depends(proveedor_ia)]

_ERRORES = (LookupError, PermissionError, AsistenteInvalido, AsistenteNoDisponible)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(404, str(exc))
    if isinstance(exc, AsistenteInvalido):
        return HTTPException(422, str(exc))
    if isinstance(exc, AsistenteNoDisponible):
        return HTTPException(409, str(exc))
    return HTTPException(403, str(exc))


class EtapaOut(BaseModel):
    clave: str
    nombre: str
    estado: str


class CompraOut(BaseModel):
    pedido_id: uuid.UUID
    pedido: str
    importe_adjudicado: Decimal | None
    preventiva: str | None
    decreto: str | None
    orden_pago: str | None


class ProximoOut(BaseModel):
    texto: str
    oficina: str | None
    destino: str | None
    te_toca: bool
    pase_sugerido: str | None
    accion: str


class CircuitoOut(BaseModel):
    expediente_id: uuid.UUID
    compra: CompraOut | None
    etapas: list[EtapaOut]
    proximo: ProximoOut | None
    dias_en_oficina: int
    dias_parado: int | None
    parado: bool


@router.get("/expedientes/{id_expediente}/circuito", response_model=CircuitoOut)
async def circuito_de_expediente(
    id_expediente: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> CircuitoOut:
    try:
        r = await circuito.resumen(session, alcance, id_expediente)
    except _ERRORES as exc:
        raise _error(exc) from exc
    c = r.compra
    p = r.proximo
    return CircuitoOut(
        expediente_id=r.expediente_id,
        compra=CompraOut(
            pedido_id=c.pedido_id,
            pedido=c.pedido,
            importe_adjudicado=c.importe_adjudicado,
            preventiva=c.preventiva,
            decreto=c.decreto,
            orden_pago=c.orden_pago,
        )
        if c
        else None,
        etapas=[EtapaOut(clave=e.clave, nombre=e.nombre, estado=e.estado.value) for e in r.etapas],
        proximo=ProximoOut(
            texto=p.texto,
            oficina=p.oficina,
            destino=p.destino.value if p.destino else None,
            te_toca=p.te_toca,
            pase_sugerido=p.pase_sugerido,
            accion=p.accion,
        )
        if p
        else None,
        dias_en_oficina=r.dias_en_oficina,
        dias_parado=r.dias_parado,
        parado=r.parado,
    )


# --- Asistente de IA ----------------------------------------------------------------------------


class DisponibilidadOut(BaseModel):
    disponible: bool
    motivo: str


@router.get("/disponibilidad", response_model=DisponibilidadOut)
async def ver_disponibilidad(
    alcance: AlcanceDep, session: SessionDep, proveedor: ProveedorDep
) -> DisponibilidadOut:
    d = await asistente.disponibilidad(session, alcance, proveedor)
    return DisponibilidadOut(disponible=d.disponible, motivo=d.motivo)


class UsoOut(BaseModel):
    gastado_usd: Decimal
    pedidos: int
    aceptadas: int
    editadas: int
    descartadas: int
    sin_usar: int


class ConfiguracionOut(BaseModel):
    activo: bool
    oficinas: list[str]
    tope_mensual_usd: Decimal
    precio_entrada_usd: Decimal
    precio_salida_usd: Decimal
    dias_parado: int | None
    leer_adjuntos: bool
    actualizado_por: str
    servicio_configurado: bool
    modelo: str
    uso_del_mes: UsoOut


class ConfiguracionIn(BaseModel):
    activo: bool
    oficinas: list[str] = Field(default_factory=list, max_length=100)
    tope_mensual_usd: str = Field(max_length=20)
    precio_entrada_usd: str = Field(max_length=20)
    precio_salida_usd: str = Field(max_length=20)
    dias_parado: int | None = None
    leer_adjuntos: bool | None = None  # None: no se cambia


async def _configuracion_out(session: AsyncSession, proveedor: ProveedorIA) -> ConfiguracionOut:
    cfg = await asistente.configuracion(session)
    uso = await asistente.uso_del_mes(session)
    return ConfiguracionOut(
        activo=cfg.activo,
        oficinas=list(cfg.oficinas),
        tope_mensual_usd=cfg.tope_mensual_usd,
        precio_entrada_usd=cfg.precio_entrada_usd,
        precio_salida_usd=cfg.precio_salida_usd,
        dias_parado=cfg.dias_parado,
        leer_adjuntos=cfg.leer_adjuntos,
        actualizado_por=cfg.actualizado_por,
        servicio_configurado=proveedor.configurado,
        modelo=get_settings().ia_modelo,
        uso_del_mes=UsoOut(
            gastado_usd=uso.gastado_usd,
            pedidos=uso.pedidos,
            aceptadas=uso.aceptadas,
            editadas=uso.editadas,
            descartadas=uso.descartadas,
            sin_usar=uso.sin_usar,
        ),
    )


@router.get("/configuracion", response_model=ConfiguracionOut)
async def ver_configuracion(
    alcance: AlcanceDep, session: SessionDep, proveedor: ProveedorDep
) -> ConfiguracionOut:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise HTTPException(403, "Solo un administrador ve la configuración del asistente.")
    return await _configuracion_out(session, proveedor)


@router.put("/configuracion", response_model=ConfiguracionOut)
async def guardar_configuracion(
    datos: ConfiguracionIn, alcance: AlcanceDep, session: SessionDep, proveedor: ProveedorDep
) -> ConfiguracionOut:
    try:
        await asistente.actualizar_configuracion(
            session,
            alcance,
            activo=datos.activo,
            oficinas=datos.oficinas,
            tope_mensual_usd=datos.tope_mensual_usd,
            precio_entrada_usd=datos.precio_entrada_usd,
            precio_salida_usd=datos.precio_salida_usd,
            dias_parado=datos.dias_parado,
            leer_adjuntos=datos.leer_adjuntos,
        )
    except _ERRORES as exc:
        raise _error(exc) from exc
    return await _configuracion_out(session, proveedor)


class ModeloOut(BaseModel):
    clave: str
    titulo: str
    texto: str
    uso: str
    # HTML del editor (limpio, armado por el servidor). None = solo texto.
    formato: str | None
    actualizado_por: str
    # Cuándo se sugiere solo (modelos de nota).
    inicio: bool = False
    tipo_codigo: str | None = None
    oficina_codigo: str | None = None
    palabras: str | None = None


class CuandoIn(BaseModel):
    inicio: bool = False
    tipo_codigo: str | None = Field(default=None, max_length=20)
    oficina_codigo: str | None = Field(default=None, max_length=10)
    palabras: str | None = Field(default=None, max_length=300)

    def a_dominio(self) -> asistente.CuandoSeSugiere:
        return asistente.CuandoSeSugiere(
            self.inicio, self.tipo_codigo, self.oficina_codigo, self.palabras
        )


class ModeloIn(BaseModel):
    texto: str = Field(default="", max_length=8000)
    formato: str | None = Field(default=None, max_length=40000)
    titulo: str | None = Field(default=None, max_length=200)
    cuando: CuandoIn | None = None


class ModeloNuevoIn(BaseModel):
    titulo: str = Field(max_length=200)
    texto: str = Field(default="", max_length=8000)
    formato: str | None = Field(default=None, max_length=40000)
    cuando: CuandoIn | None = None


def _modelo_out(f: ModeloTextoModel) -> ModeloOut:
    return ModeloOut(
        clave=f.clave,
        titulo=f.titulo,
        texto=f.texto,
        uso=f.uso,
        formato=a_html(leer_html(f.formato)) if f.formato else None,
        actualizado_por=f.actualizado_por,
        inicio=f.inicio,
        tipo_codigo=f.tipo_codigo,
        oficina_codigo=f.oficina_codigo,
        palabras=f.palabras,
    )


@router.get("/modelos", response_model=list[ModeloOut])
async def ver_modelos(alcance: AlcanceDep, session: SessionDep) -> list[ModeloOut]:
    try:
        filas = await asistente.modelos(session, alcance)
    except _ERRORES as exc:
        raise _error(exc) from exc
    return [_modelo_out(f) for f in filas]


@router.post("/modelos", response_model=ModeloOut, status_code=201)
async def nuevo_modelo(datos: ModeloNuevoIn, alcance: AlcanceDep, session: SessionDep) -> ModeloOut:
    try:
        f = await asistente.crear_modelo(
            session,
            alcance,
            datos.titulo,
            datos.texto,
            datos.formato,
            datos.cuando.a_dominio() if datos.cuando else None,
        )
    except _ERRORES as exc:
        raise _error(exc) from exc
    return _modelo_out(f)


@router.put("/modelos/{clave}", response_model=ModeloOut)
async def guardar_modelo(
    clave: str, datos: ModeloIn, alcance: AlcanceDep, session: SessionDep
) -> ModeloOut:
    try:
        f = await asistente.actualizar_modelo(
            session,
            alcance,
            clave[:30],
            datos.texto,
            datos.formato,
            datos.titulo,
            datos.cuando.a_dominio() if datos.cuando else None,
        )
    except _ERRORES as exc:
        raise _error(exc) from exc
    return _modelo_out(f)


@router.delete("/modelos/{clave}", status_code=204)
async def borrar_modelo(clave: str, alcance: AlcanceDep, session: SessionDep) -> None:
    try:
        await asistente.borrar_modelo(session, alcance, clave[:30])
    except _ERRORES as exc:
        raise _error(exc) from exc


class SugerenciaIn(BaseModel):
    tipo: Tipo
    instruccion: str | None = Field(default=None, max_length=2000)
    destino: str | None = Field(default=None, max_length=12)


class SugerenciaOut(BaseModel):
    id: uuid.UUID
    tipo: str
    texto: str
    advertencias: list[str]
    datos_ocultados: int
    costo_usd: Decimal
    resultado: str


def _sugerencia_out(f: SugerenciaModel) -> SugerenciaOut:
    return SugerenciaOut(
        id=f.id,
        tipo=f.tipo,
        texto=f.texto,
        advertencias=[str(a) for a in f.advertencias],
        datos_ocultados=f.datos_ocultados,
        costo_usd=f.costo_usd,
        resultado=f.resultado,
    )


@router.post(
    "/expedientes/{id_expediente}/sugerencias", response_model=SugerenciaOut, status_code=201
)
async def pedir_sugerencia(
    id_expediente: uuid.UUID,
    datos: SugerenciaIn,
    alcance: AlcanceDep,
    session: SessionDep,
    proveedor: ProveedorDep,
) -> SugerenciaOut:
    try:
        fila = await asistente.sugerir(
            session, alcance, proveedor, id_expediente, datos.tipo, datos.instruccion, datos.destino
        )
    except _ERRORES as exc:
        raise _error(exc) from exc
    return _sugerencia_out(fila)


class ResultadoIn(BaseModel):
    texto_final: str | None = Field(default=None, max_length=20_000)


@router.post("/sugerencias/{id_sugerencia}/resultado", response_model=SugerenciaOut)
async def registrar_resultado(
    id_sugerencia: uuid.UUID, datos: ResultadoIn, alcance: AlcanceDep, session: SessionDep
) -> SugerenciaOut:
    try:
        fila = await asistente.resolver(session, alcance, id_sugerencia, datos.texto_final)
    except _ERRORES as exc:
        raise _error(exc) from exc
    return _sugerencia_out(fila)
