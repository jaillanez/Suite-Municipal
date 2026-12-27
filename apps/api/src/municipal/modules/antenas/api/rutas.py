"""Antenas. Es el único módulo al que entra alguien de afuera (la empresa que inspecciona): por eso
usa `IdentificadoDep` y cada operación controla qué puede hacer cada uno."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.antenas.api import esquemas as e
from municipal.modules.antenas.api.esquemas import hacer
from municipal.modules.antenas.application import comun, cuenta, registro
from municipal.modules.antenas.domain.reglas import ANUALES
from municipal.modules.antenas.infrastructure.models import AntenaModel
from municipal.modules.identidad.api.deps import IdentificadoDep
from municipal.modules.rentas.application.servicio import conceptos
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/antenas", tags=["antenas"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/acceso", response_model=e.AccesoOut)
async def acceso(actor: IdentificadoDep, session: SessionDep) -> e.AccesoOut:
    return e.acceso_out(await hacer(comun.acceso(session, actor)))


@router.get("/panel", response_model=e.PanelOut)
async def panel(actor: IdentificadoDep, session: SessionDep) -> e.PanelOut:
    p = await hacer(registro.panel(session, actor))
    return e.PanelOut(
        acceso=e.acceso_out(p.acceso),
        cantidades=p.cantidades,
        deuda_vencida=p.deuda_vencida,
        cobrado=p.cobrado,
        planes_atrasados=p.planes_atrasados,
    )


# --- Configuración -----------------------------------------------------------------------------


@router.get("/configuracion", response_model=e.ConfiguracionOut)
async def ver_configuracion(actor: IdentificadoDep, session: SessionDep) -> e.ConfiguracionOut:
    a = await hacer(comun.acceso(session, actor))
    if not a.municipio:
        await hacer(_negar())
    nombres = {c.codigo: c.nombre for c in await conceptos(session)}
    return e.ConfiguracionOut(
        ajustes=e.AjustesIn.model_validate(a.config),
        documentos=[
            e.RenglonOut(id=d.id, texto=d.nombre, activo=d.activo, obligatorio=d.obligatorio)
            for d in await comun.documentos(session, todos=True)
        ],
        controles=[
            e.RenglonOut(id=c.id, texto=c.texto, activo=c.activo)
            for c in await comun.controles(session, todos=True)
        ],
        oficinas=[e.OficinaOut.model_validate(o) for o in await comun.oficinas(session)],
        importes=[e.OpcionOut(valor=c, etiqueta=nombres.get(c, c)) for c in ANUALES],
        elige_oficinas=a.admin,
        actualizado_en=a.config.actualizado_en,
        actualizado_por=a.config.actualizado_por,
    )


async def _negar() -> None:
    raise comun.SinPermisoAntenas("La configuración de Antenas la maneja el municipio.")


@router.put("/configuracion", status_code=204)
async def guardar_configuracion(
    cuerpo: e.ConfiguracionIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(
        comun.guardar_configuracion(
            session,
            actor,
            cuerpo.ajustes.model_dump(),
            [r.renglon() for r in cuerpo.documentos],
            [r.renglon() for r in cuerpo.controles],
        )
    )


# --- Contribuyentes ----------------------------------------------------------------------------


class BuscarTitularIn(BaseModel):
    # En el cuerpo y no en la dirección: el CUIT no queda en los registros de acceso.
    q: str = Field(default="", max_length=200)


@router.post("/titulares/buscar", response_model=list[e.FilaTitularOut])
async def buscar_titulares(
    cuerpo: BuscarTitularIn, actor: IdentificadoDep, session: SessionDep
) -> list[e.FilaTitularOut]:
    return [
        e.FilaTitularOut(
            **e.titular_out(f.titular).model_dump(), antenas=f.antenas, vencida=f.vencida
        )
        for f in await hacer(registro.titulares(session, actor, cuerpo.q))
    ]


@router.post("/titulares", response_model=e.IdOut, status_code=201)
async def crear_titular(
    cuerpo: e.TitularIn, actor: IdentificadoDep, session: SessionDep
) -> e.IdOut:
    return e.IdOut(
        id=await hacer(registro.guardar_titular(session, actor, None, cuerpo.model_dump()))
    )


@router.put("/titulares/{id_}", status_code=204)
async def editar_titular(
    id_: uuid.UUID, cuerpo: e.TitularIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(registro.guardar_titular(session, actor, id_, cuerpo.model_dump()))


@router.get("/titulares/{id_}", response_model=e.FichaTitularOut)
async def ver_titular(
    id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep
) -> e.FichaTitularOut:
    f = await hacer(registro.ver_titular(session, actor, id_))
    numeros = await _numeros(session, f.cuenta)
    return e.FichaTitularOut(
        titular=e.titular_out(f.titular),
        acceso=e.acceso_out(f.acceso),
        antenas=[e.antena_out(x) for x in f.antenas],
        cargos=[e.cargo_out(c, numeros) for c in f.cuenta.cargos],
        planes=[e.plan_breve(p) for p in f.cuenta.planes],
        boletas=[e.boleta_out(b) for b in f.cuenta.boletas],
        vencida=f.cuenta.vencida,
        solo_vencidas=f.acceso.config.plan_solo_vencidas,
        cuotas_maximas=f.acceso.config.cuotas_maximas,
        dias_primera_cuota=f.acceso.config.dias_primera_cuota,
    )


async def _numeros(session: AsyncSession, c: cuenta.Cuenta) -> dict[uuid.UUID, int]:
    """El número de cada antena, también de las que ya son de otro contribuyente."""
    r = {}
    for id_ in {x.cargo.antena_id for x in c.cargos}:
        x = await session.get(AntenaModel, id_)
        if x is not None:
            r[id_] = x.numero
    return r


# --- Antenas -----------------------------------------------------------------------------------


class BuscarIn(BaseModel):
    q: str = Field(default="", max_length=200)
    ver: str = Field(default="activas", max_length=20)
    titular_id: uuid.UUID | None = None
    pagina: int = Field(default=1, ge=1, le=100_000)


@router.post("/buscar", response_model=e.ListaOut)
async def buscar(cuerpo: BuscarIn, actor: IdentificadoDep, session: SessionDep) -> e.ListaOut:
    return e.lista_out(await hacer(registro.buscar_antenas(session, actor, **cuerpo.model_dump())))


@router.post("", response_model=e.IdOut, status_code=201)
async def crear(cuerpo: e.AntenaNuevaIn, actor: IdentificadoDep, session: SessionDep) -> e.IdOut:
    id_ = await hacer(
        registro.crear_antena(
            session,
            actor,
            cuerpo.titular_id,
            cuerpo.datos(),
            existente=cuerpo.existente,
            desde=cuerpo.desde,
        )
    )
    return e.IdOut(id=id_)


class PlanillaIn(e.ArchivoIn):
    guardar: bool = False


@router.post("/planilla", response_model=e.ImportacionOut)
async def planilla(
    cuerpo: PlanillaIn, actor: IdentificadoDep, session: SessionDep
) -> e.ImportacionOut:
    """Sin `guardar` solo muestra qué se cargaría."""
    r = await hacer(registro.importar(session, actor, cuerpo.contenido(), guardar=cuerpo.guardar))
    return e.ImportacionOut(
        nuevas=[e.fila_planilla(f) for f in r.nuevas],
        repetidas=len(r.repetidas),
        con_problemas=[e.fila_planilla(f) for f in r.con_problemas],
        contribuyentes_nuevos=r.contribuyentes_nuevos,
    )


@router.get("/anual", response_model=e.AnualOut)
async def ver_anual(actor: IdentificadoDep, session: SessionDep) -> e.AnualOut:
    return e.anual_out(await hacer(cuenta.ver_anual(session, actor)))


@router.post("/anual", response_model=e.AnualOut)
async def generar_anual(actor: IdentificadoDep, session: SessionDep) -> e.AnualOut:
    return e.anual_out(await hacer(cuenta.generar_anual(session, actor)))


@router.get("/archivos/{id_}")
async def ver_archivo(id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep) -> Response:
    f = await hacer(registro.archivo(session, actor, id_))
    return Response(
        f.contenido,
        media_type=f.tipo,
        headers={
            "Content-Disposition": f'inline; filename="{f.nombre}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/cargos/{id_}/anular", status_code=204)
async def anular_cargo(
    id_: uuid.UUID, cuerpo: e.MotivoIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(cuenta.anular_cargo(session, actor, id_, cuerpo.motivo))


# --- Boletas -----------------------------------------------------------------------------------


@router.post("/boletas", response_model=e.IdOut, status_code=201)
async def emitir_boleta(cuerpo: e.CargosIn, actor: IdentificadoDep, session: SessionDep) -> e.IdOut:
    return e.IdOut(id=await hacer(cuenta.emitir_boleta(session, actor, cuerpo.cargos)))


@router.post("/cuotas/{id_}/boleta", response_model=e.IdOut, status_code=201)
async def emitir_cuota(id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep) -> e.IdOut:
    return e.IdOut(id=await hacer(cuenta.emitir_cuota(session, actor, id_)))


@router.get("/boletas/{id_}", response_model=e.BoletaOut)
async def ver_boleta(id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep) -> e.BoletaOut:
    d = await hacer(cuenta.ver_boleta(session, actor, id_))
    x = d.boleta.liquidacion
    return e.BoletaOut(
        **e.boleta_out(d.boleta).model_dump(),
        titular=e.titular_out(d.titular),
        referencia=x.referencia,
        nomenclatura=x.objeto_numero,
        normas=x.normas,
        motivo_anulacion=x.motivo_anulacion,
        creada_por=x.creada_por,
        creada_en=x.creada_en,
        codigo_barras=d.codigo_barras,
        lineas=[
            e.LineaOut(
                nombre=y.nombre,
                importe=y.importe,
                pasos=[e.PasoOut.model_validate(p) for p in y.pasos],
            )
            for y in d.lineas
        ],
        puede_anular=d.puede_anular,
    )


@router.post("/boletas/{id_}/anular", status_code=204)
async def anular_boleta(
    id_: uuid.UUID, cuerpo: e.MotivoIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(cuenta.anular_boleta(session, actor, id_, cuerpo.motivo))


# --- Planes de pago ----------------------------------------------------------------------------


@router.post("/planes/calcular", response_model=e.PropuestaOut)
async def calcular_plan(
    cuerpo: e.PlanIn, actor: IdentificadoDep, session: SessionDep
) -> e.PropuestaOut:
    p = await hacer(
        cuenta.calcular_plan(
            session, actor, cuerpo.cargos, cuerpo.modalidad, cuerpo.cuotas, cuerpo.primera
        )
    )
    return e.PropuestaOut(
        capital=p.capital,
        interes_mora=p.interes_mora,
        quita=p.quita,
        tasa=p.tasa,
        total=p.total,
        cuotas=[e.CuotaCalculadaOut.model_validate(c) for c in p.cuotas],
        boletas=[b.numero for b in p.boletas],
    )


@router.post("/planes", response_model=e.IdOut, status_code=201)
async def crear_plan(cuerpo: e.PlanNuevoIn, actor: IdentificadoDep, session: SessionDep) -> e.IdOut:
    id_ = await hacer(
        cuenta.crear_plan(
            session,
            actor,
            cuerpo.cargos,
            cuerpo.modalidad,
            cuerpo.cuotas,
            cuerpo.primera,
            cuerpo.total,
        )
    )
    return e.IdOut(id=id_)


@router.get("/planes/{id_}", response_model=e.PlanOut)
async def ver_plan(id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep) -> e.PlanOut:
    d = await hacer(cuenta.ver_plan(session, actor, id_))
    p = d.leido.plan
    numeros = {x.id: x for x in d.antenas}
    vivo = d.leido.situacion in ("al_dia", "atrasado")
    return e.PlanOut(
        plan=e.plan_breve(d.leido),
        titular=e.titular_out(d.titular),
        capital=p.capital,
        interes_mora=p.interes_mora,
        quita=p.quita,
        tasa=p.tasa,
        sistema_interes=p.sistema_interes,
        motivo_baja=p.motivo_baja,
        baja_el=p.baja_el,
        creado_por=p.creado_por,
        deuda=[
            f"Antena {numeros[c.antena_id].numero}, {numeros[c.antena_id].domicilio}: {c.detalle}"
            for c in d.cargos
        ],
        cuotas=[
            e.CuotaOut(
                id=c.cuota.id,
                numero=c.cuota.numero,
                vence_el=c.cuota.vence_el,
                capital=c.cuota.capital,
                interes=c.cuota.interes,
                importe=c.importe,
                pagada=c.pagada,
                vencida=c.vencida and vivo,
                boleta=None if c.boleta is None else e.boleta_out(c.boleta),
            )
            for c in d.leido.cuotas
        ],
        puede_emitir=d.acceso.emite and vivo,
        puede_baja=d.acceso.anula and vivo,
    )


@router.post("/planes/{id_}/baja", status_code=204)
async def baja_plan(
    id_: uuid.UUID, cuerpo: e.MotivoIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(cuenta.baja_plan(session, actor, id_, cuerpo.motivo))


# --- Una antena --------------------------------------------------------------------------------


@router.get("/{id_}", response_model=e.FichaAntenaOut)
async def ver(
    id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep, cfg: SettingsDep
) -> e.FichaAntenaOut:
    f = await hacer(registro.ver_antena(session, actor, id_))
    archivos = {a.id: (a, e.ArchivoOut.model_validate(a)) for a in f.archivos}
    del_papel = {a.documento_id: o for a, o in archivos.values() if a.documento_id is not None}
    return e.FichaAntenaOut(
        antena=e.antena_out(f.antena),
        titular=e.titular_out(f.titular),
        acceso=e.acceso_out(f.acceso),
        falta=f.falta,
        papeles=[
            e.PapelOut(
                id=p.id, nombre=p.nombre, obligatorio=p.obligatorio, archivo=del_papel.get(p.id)
            )
            for p in f.papeles
        ],
        inspecciones=[
            e.inspeccion_out(i, [o for a, o in archivos.values() if a.inspeccion_id == i.id])
            for i in f.inspecciones
        ],
        controles=[
            e.RenglonOut(id=c.id, texto=c.texto, activo=True)
            for c in await comun.controles(session)
        ],
        cargos=[e.cargo_out(c, {f.antena.id: f.antena.numero}) for c in f.cargos],
        faltan_para_habilitar=f.faltan_para_habilitar,
        aviso_anual=f.aviso_anual,
        anual_cargada=f.anual_cargada,
        habilitacion_liquidada=f.habilitacion_liquidada,
        dias_subsanar=f.acceso.config.dias_subsanar,
        archivo_max_mb=cfg.habilitaciones_archivo_max_mb,
    )


@router.put("/{id_}", status_code=204)
async def editar(
    id_: uuid.UUID, cuerpo: e.AntenaIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(registro.editar_antena(session, actor, id_, cuerpo.titular_id, cuerpo.datos()))


@router.post("/{id_}/baja", status_code=204)
async def baja(
    id_: uuid.UUID, cuerpo: e.MotivoIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(registro.baja_antena(session, actor, id_, cuerpo.motivo))


@router.post("/{id_}/reactivar", status_code=204)
async def reactivar(id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep) -> None:
    await hacer(registro.reactivar_antena(session, actor, id_))


@router.post("/{id_}/liquidar-habilitacion", status_code=204)
async def liquidar_habilitacion(
    id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(cuenta.liquidar_habilitacion(session, actor, id_))


class HabilitarIn(BaseModel):
    fecha: date


@router.post("/{id_}/habilitar", status_code=204)
async def habilitar(
    id_: uuid.UUID, cuerpo: HabilitarIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(registro.habilitar(session, actor, id_, cuerpo.fecha))


@router.post("/{id_}/anual", status_code=204)
async def anual_de_una(id_: uuid.UUID, actor: IdentificadoDep, session: SessionDep) -> None:
    await hacer(cuenta.generar_anual(session, actor, id_))


@router.post("/{id_}/deuda", status_code=204)
async def deuda(
    id_: uuid.UUID, cuerpo: e.DeudaIn, actor: IdentificadoDep, session: SessionDep
) -> None:
    await hacer(
        cuenta.cargar_deuda(
            session,
            actor,
            id_,
            anio=cuerpo.anio,
            monto=cuerpo.importe,
            al=cuerpo.al,
            aclaracion=cuerpo.aclaracion,
        )
    )


@router.post("/{id_}/papeles/{documento_id}", status_code=204)
async def subir_papel(
    id_: uuid.UUID,
    documento_id: uuid.UUID,
    cuerpo: e.ArchivoIn,
    actor: IdentificadoDep,
    session: SessionDep,
    cfg: SettingsDep,
) -> None:
    await hacer(
        registro.subir_papel(
            session,
            actor,
            id_,
            documento_id,
            cuerpo.recibido(),
            cfg.habilitaciones_archivo_max_mb,
        )
    )


@router.post("/{id_}/inspecciones", status_code=204)
async def inspeccionar(
    id_: uuid.UUID,
    cuerpo: e.InspeccionIn,
    actor: IdentificadoDep,
    session: SessionDep,
    cfg: SettingsDep,
) -> None:
    await hacer(
        registro.registrar_inspeccion(
            session,
            actor,
            id_,
            fecha=cuerpo.fecha,
            inspector=cuerpo.inspector,
            cumple={c.id: c.cumple for c in cuerpo.controles},
            observaciones=cuerpo.observaciones,
            subsanar_hasta=cuerpo.subsanar_hasta,
            archivos=[x.recibido() for x in cuerpo.archivos],
            maximo_mb=cfg.habilitaciones_archivo_max_mb,
        )
    )
