"""API de las diferencias para revisar (Tesorería → Diferencias)."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from municipal.modules.bancos.api.rutas import (
    ERRORES,
    AlcanceDep,
    SessionDep,
    _celda,
    _error,
)
from municipal.modules.bancos.application import diferencias as d
from municipal.modules.bancos.domain.diferencias import (
    ETIQUETA_CLASE,
    ETIQUETA_REVISION,
    Revision,
)

router = APIRouter(prefix="/api/v1/bancos/diferencias", tags=["bancos"])


class ItemOut(BaseModel):
    id: uuid.UUID
    fecha: date
    concepto: str
    comprobante: str
    importe: Decimal  # con signo


class DiferenciaOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    cuenta: str
    conciliacion_id: uuid.UUID
    desde: date
    hasta: date
    periodo_cerrado: bool
    fecha: date
    canal: str
    clase: str
    clase_etiqueta: str
    importe: Decimal  # libro − banco
    puede_ser_comision: bool
    nota: str
    conciliado_por: str
    conciliado_en: datetime
    automatico: bool
    banco: list[ItemOut]
    libro: list[ItemOut]


class RevisadaOut(BaseModel):
    id: uuid.UUID
    cuenta: str
    como: str
    como_etiqueta: str
    total: Decimal
    resto: Decimal
    nota: str
    revisado_por: str
    revisado_en: datetime
    deshacible: bool
    diferencias: list[DiferenciaOut]
    banco: list[ItemOut]
    libro: list[ItemOut]


class OpcionOut(BaseModel):
    valor: str
    etiqueta: str


class ListaOut(BaseModel):
    pendientes: list[DiferenciaOut]
    revisadas: list[RevisadaOut]
    total: Decimal
    cuentas: list[OpcionOut]
    canales: list[str]
    clases: list[OpcionOut]
    opera: bool


def _items(lista: list[d.Item]) -> list[ItemOut]:
    return [
        ItemOut(
            id=x.id,
            fecha=x.fecha,
            concepto=x.concepto,
            comprobante=x.comprobante,
            importe=x.importe,
        )
        for x in lista
    ]


def _diferencia(x: d.Diferencia) -> DiferenciaOut:
    return DiferenciaOut(
        id=x.grupo.id,
        cuenta_id=x.cuenta.id,
        cuenta=f"{x.cuenta.banco} n.º {x.cuenta.numero}",
        conciliacion_id=x.extracto.id,
        desde=x.extracto.desde,
        hasta=x.extracto.hasta,
        periodo_cerrado=x.extracto.cerrado,
        fecha=x.fecha,
        canal=x.canal,
        clase=x.clase.value,
        clase_etiqueta=ETIQUETA_CLASE[x.clase],
        importe=x.importe,
        puede_ser_comision=x.puede_ser_comision,
        nota=x.grupo.nota,
        conciliado_por=x.grupo.conciliado_por,
        conciliado_en=x.grupo.conciliado_en,
        automatico=x.grupo.automatico,
        banco=_items(x.banco),
        libro=_items(x.libro),
    )


async def _listar(
    session: SessionDep,
    alcance: AlcanceDep,
    cuenta: uuid.UUID | None = None,
    canal: Annotated[str, Query(max_length=80)] = "",
    clase: Annotated[str, Query(max_length=20)] = "",
    desde: date | None = None,
    hasta: date | None = None,
) -> ListaOut:
    try:
        x = await d.listar(
            session, alcance, cuenta=cuenta, canal=canal, clase=clase, desde=desde, hasta=hasta
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return ListaOut(
        pendientes=[_diferencia(f) for f in x.pendientes],
        revisadas=[
            RevisadaOut(
                id=r.grupo.id,
                cuenta=f"{r.cuenta.banco} n.º {r.cuenta.numero}",
                como=r.grupo.revision or "",
                como_etiqueta=ETIQUETA_REVISION[Revision(r.grupo.revision or "")],
                total=r.total,
                resto=r.grupo.resto or Decimal("0.00"),
                nota=r.grupo.nota,
                revisado_por=r.grupo.conciliado_por,
                revisado_en=r.grupo.conciliado_en,
                deshacible=r.deshacible,
                diferencias=[_diferencia(f) for f in r.diferencias],
                banco=_items(r.banco),
                libro=_items(r.libro),
            )
            for r in x.revisadas
        ],
        total=sum((f.importe for f in x.pendientes), Decimal("0.00")),
        cuentas=[
            OpcionOut(valor=str(c.id), etiqueta=f"{c.banco} n.º {c.numero}") for c in x.cuentas
        ],
        canales=x.canales,
        clases=[OpcionOut(valor=k.value, etiqueta=v) for k, v in ETIQUETA_CLASE.items()],
        opera=x.opera,
    )


@router.get("", response_model=ListaOut)
async def listar(
    alcance: AlcanceDep,
    session: SessionDep,
    cuenta: uuid.UUID | None = None,
    canal: Annotated[str, Query(max_length=80)] = "",
    clase: Annotated[str, Query(max_length=20)] = "",
    desde: date | None = None,
    hasta: date | None = None,
) -> ListaOut:
    """Las diferencias sin revisar y las revisadas, por cuenta, período y fecha."""
    return await _listar(session, alcance, cuenta, canal, clase, desde, hasta)


_NUMERO = re.compile(r"-?\d+,\d{2}")


def _coma(x: Decimal) -> str:
    return f"{x:.2f}".replace(".", ",")


def _detalle(lista: list[ItemOut]) -> str:
    return " | ".join(f"{x.fecha:%d/%m/%Y} {x.concepto} {_coma(x.importe)}" for x in lista)


@router.get(".csv")
async def csv(
    alcance: AlcanceDep,
    session: SessionDep,
    cuenta: uuid.UUID | None = None,
    canal: Annotated[str, Query(max_length=80)] = "",
    clase: Annotated[str, Query(max_length=20)] = "",
    desde: date | None = None,
    hasta: date | None = None,
) -> Response:
    """Las diferencias sin revisar, para abrir en Excel."""
    r = await _listar(session, alcance, cuenta, canal, clase, desde, hasta)
    filas = [
        [
            "Cuenta",
            "Período",
            "Fecha",
            "Empresa",
            "Destino",
            "Total del banco",
            "Total del libro",
            "Diferencia (libro - banco)",
            "Nota",
            "Detalle del banco",
            "Detalle del libro",
        ]
    ]
    for x in r.pendientes:
        filas.append(
            [
                x.cuenta,
                f"{x.desde:%d/%m/%Y} al {x.hasta:%d/%m/%Y}",
                f"{x.fecha:%d/%m/%Y}",
                x.canal,
                x.clase_etiqueta,
                _coma(sum((i.importe for i in x.banco), Decimal("0.00"))),
                _coma(sum((i.importe for i in x.libro), Decimal("0.00"))),
                _coma(x.importe),
                x.nota,
                _detalle(x.banco),
                _detalle(x.libro),
            ]
        )
    filas.append(["Total", "", "", "", "", "", "", _coma(r.total), "", "", ""])
    # Los importes negativos van tal cual, para que Excel los tome como número.
    texto = (
        "\r\n".join(
            ";".join(x if _NUMERO.fullmatch(x) else _celda(x) for x in fila) for fila in filas
        )
        + "\r\n"
    )
    return Response(
        content=("\ufeff" + texto).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="diferencias.csv"'},
    )


class MarcadasIn(BaseModel):
    diferencias: list[uuid.UUID] = Field(max_length=d.MAXIMO_MARCADAS)


class BuscarIn(MarcadasIn):
    buscar: str = Field(default="", max_length=100)


class CandidatoOut(ItemOut):
    es_banco: bool
    resto: Decimal


class OpcionesOut(BaseModel):
    total: Decimal
    candidatos: list[CandidatoOut]
    libro_anterior: bool
    comisiones_cargadas: list[ItemOut]


@router.post("/candidatos", response_model=OpcionesOut)
async def candidatos(cuerpo: BuscarIn, alcance: AlcanceDep, session: SessionDep) -> OpcionesOut:
    """Lo suelto del banco y del libro que puede explicar las marcadas. No cambia nada."""
    try:
        x = await d.candidatos(session, alcance, cuerpo.diferencias, cuerpo.buscar)
    except ERRORES as exc:
        raise _error(exc) from exc
    return OpcionesOut(
        total=x.total,
        candidatos=[
            CandidatoOut(
                id=c.item.id,
                fecha=c.item.fecha,
                concepto=c.item.concepto,
                comprobante=c.item.comprobante,
                importe=c.item.importe,
                es_banco=c.es_banco,
                resto=c.resto,
            )
            for c in x.candidatos
        ],
        libro_anterior=x.libro_anterior,
        comisiones_cargadas=_items(x.comisiones_cargadas),
    )


class ConciliarIn(MarcadasIn):
    renglones: list[uuid.UUID] = Field(default=[], max_length=500)
    movimientos: list[uuid.UUID] = Field(default=[], max_length=500)
    nota: str = Field(default="", max_length=400)


class HechoOut(BaseModel):
    revisiones: int
    resto: Decimal


@router.post("/conciliar", response_model=HechoOut)
async def conciliar(cuerpo: ConciliarIn, alcance: AlcanceDep, session: SessionDep) -> HechoOut:
    """Con lo suelto que se eligió o, sin nada elegido, las marcadas entre sí."""
    try:
        g = await d.conciliar(
            session,
            alcance,
            cuerpo.diferencias,
            cuerpo.renglones,
            cuerpo.movimientos,
            cuerpo.nota,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return HechoOut(revisiones=1, resto=g.resto or Decimal("0.00"))


class LibroIn(MarcadasIn):
    juntas: bool
    fecha: date | None = None
    concepto: str = Field(default="", max_length=400)
    ya_revisado: bool = False


@router.post("/al-libro", response_model=HechoOut)
async def al_libro(cuerpo: LibroIn, alcance: AlcanceDep, session: SessionDep) -> HechoOut:
    """Como movimiento del libro: uno por todas o uno por cada una."""
    try:
        hechas = await d.pasar_al_libro(
            session,
            alcance,
            cuerpo.diferencias,
            juntas=cuerpo.juntas,
            fecha=cuerpo.fecha,
            concepto=cuerpo.concepto,
            ya_revisado=cuerpo.ya_revisado,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return HechoOut(revisiones=len(hechas), resto=Decimal("0.00"))


class DestinoIn(MarcadasIn):
    es_comision: bool
    nota: str = Field(default="", max_length=400)


@router.post("/destino", response_model=HechoOut)
async def destino(cuerpo: DestinoIn, alcance: AlcanceDep, session: SessionDep) -> HechoOut:
    """Comisión de la empresa o para revisar."""
    try:
        n = await d.clasificar(
            session, alcance, cuerpo.diferencias, cuerpo.es_comision, cuerpo.nota
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return HechoOut(revisiones=n, resto=Decimal("0.00"))


@router.post("/revisiones/{id_revision}/deshacer", status_code=204)
async def deshacer(id_revision: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> None:
    try:
        await d.deshacer(session, alcance, id_revision)
    except ERRORES as exc:
        raise _error(exc) from exc
