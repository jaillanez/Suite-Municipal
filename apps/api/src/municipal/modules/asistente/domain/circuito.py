"""Dónde está un expediente dentro de su circuito y cuál es el próximo paso.

No agrega reglas nuevas: traduce los estados que ya calculan Compras (pedido), Gasto (preventiva
a decreto; remito, factura y compromiso) y Tesorería (orden de pago a recibo) a una sola lista de
etapas, para que la pantalla del expediente muestre el recorrido completo y diga qué falta y qué
oficina tiene que hacerlo.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class EstadoEtapa(StrEnum):
    HECHA = "hecha"
    ACTUAL = "actual"
    PENDIENTE = "pendiente"


class Destino(StrEnum):
    """Dónde se hace el próximo paso."""

    PEDIDO = "pedido"  # en la pantalla del pedido de compra
    EXPEDIENTE = "expediente"  # en el mismo expediente (recibir, actuación, pase)


# Etapas del expediente de compra, en el orden del circuito real (Expte 8192-D-2026).
ETAPAS: tuple[tuple[str, str], ...] = (
    ("pedido", "Pedido"),
    ("cotizacion", "Cotización"),
    ("preventiva", "Preventiva"),
    ("auditoria", "Auditoría"),
    ("dictamen", "Dictamen"),
    ("decreto", "Decreto"),
    ("recepcion", "Remito y factura"),
    ("compromiso", "Compromiso"),
    ("orden", "Orden de pago"),
    ("pago", "Pago"),
)


@dataclass(frozen=True, slots=True)
class Oficinas:
    """Oficinas que la configuración asigna a cada paso (las mismas que usan los módulos)."""

    compras: str
    contaduria: str
    hacienda: str
    auditoria: str
    legal: str
    intendencia: str
    suministro: str
    tesoreria: str


@dataclass(frozen=True, slots=True)
class EstadoCompra:
    """Estados ya calculados por cada módulo (sus valores de texto)."""

    pedido: str  # borrador | confirmado | adjudicado
    oficina_solicitante: str
    gasto: str | None = None  # preventiva | factibilidad | intervencion | dictamen | decreto…
    ejecucion: str | None = None  # recepcion | facturas | compromiso | comprometido
    tesoreria: str | None = None  # orden | intervencion | pago | recibos | pagada


@dataclass(frozen=True, slots=True)
class Paso:
    """Qué falta. `oficina` es la que tiene que hacerlo; None si ya no falta nada."""

    etapa: str | None
    texto: str
    oficina: str | None


def paso_de_compra(e: EstadoCompra, o: Oficinas) -> Paso:
    if e.pedido == "borrador":
        return Paso("pedido", "Falta confirmar el pedido", e.oficina_solicitante)
    if e.pedido == "confirmado":
        return Paso("cotizacion", "Faltan los presupuestos y el cuadro comparativo", o.compras)
    gasto = {
        "preventiva": Paso("preventiva", "Falta la imputación preventiva", o.contaduria),
        "factibilidad": Paso("preventiva", "Falta la factibilidad financiera", o.hacienda),
        "intervencion": Paso("auditoria", "Falta la intervención preventiva", o.auditoria),
        "dictamen": Paso("dictamen", "Falta el dictamen", o.legal),
        "decreto": Paso("decreto", "Falta registrar el decreto", o.intendencia),
    }
    if e.gasto in gasto:
        return gasto[e.gasto]
    ejecucion = {
        "recepcion": Paso("recepcion", "Falta el remito conformado", o.suministro),
        "facturas": Paso("recepcion", "Faltan las facturas", o.compras),
        "compromiso": Paso("compromiso", "Falta el compromiso de gastos", o.contaduria),
    }
    if e.ejecucion in ejecucion:
        return ejecucion[e.ejecucion]
    tesoreria = {
        "orden": Paso("orden", "Falta la orden de pago", o.contaduria),
        "intervencion": Paso("orden", "Falta la intervención concomitante", o.auditoria),
        "pago": Paso("pago", "Falta pagar", o.tesoreria),
        "recibos": Paso("pago", "Faltan los recibos de los proveedores", o.tesoreria),
    }
    if e.tesoreria in tesoreria:
        return tesoreria[e.tesoreria]
    if e.tesoreria == "pagada":
        return Paso(None, "Pagado: el expediente está listo para archivar", None)
    # Autorizado y comprometido sin estado de Tesorería todavía: falta la orden de pago.
    return Paso("orden", "Falta la orden de pago", o.contaduria)


def etapas(actual: str | None) -> list[tuple[str, str, EstadoEtapa]]:
    """Las etapas con su estado: antes de la actual, hechas; después, pendientes.
    `actual` None = todas hechas."""
    claves = [clave for clave, _ in ETAPAS]
    if actual is not None and actual not in claves:
        raise ValueError(f"Etapa desconocida: {actual}")
    indice = len(claves) if actual is None else claves.index(actual)
    resultado: list[tuple[str, str, EstadoEtapa]] = []
    for i, (clave, nombre) in enumerate(ETAPAS):
        if i < indice:
            estado = EstadoEtapa.HECHA
        elif i == indice:
            estado = EstadoEtapa.ACTUAL
        else:
            estado = EstadoEtapa.PENDIENTE
        resultado.append((clave, nombre, estado))
    return resultado


@dataclass(frozen=True, slots=True)
class Situacion:
    estado: str  # en_oficina | en_pase | archivado
    oficina_actual: str
    pase_destino: str | None


@dataclass(frozen=True, slots=True)
class ProximoPaso:
    texto: str
    oficina: str | None  # quién tiene que hacerlo
    destino: Destino | None
    te_toca: bool  # el usuario está en la oficina que tiene que hacerlo y el expediente está ahí
    pase_sugerido: str | None  # a qué oficina conviene darle pase para que siga


def proximo_paso(
    s: Situacion, paso: Paso | None, mias: frozenset[str], es_compra: bool
) -> ProximoPaso | None:
    """Combina dónde está el expediente con lo que falta del circuito.

    - Archivado: no hay próximo paso.
    - En pase: lo primero es que la oficina de destino lo reciba.
    - En una oficina que no es la que tiene que actuar: sugerir el pase a esa oficina.
    """
    if s.estado == "archivado":
        return None
    if s.estado == "en_pase" and s.pase_destino is not None:
        return ProximoPaso(
            "Falta que la oficina de destino reciba el expediente",
            s.pase_destino,
            Destino.EXPEDIENTE,
            s.pase_destino in mias,
            None,
        )
    tiene = s.oficina_actual in mias
    if paso is None:
        texto = (
            "Agregar una actuación, dar pase o archivar"
            if not es_compra
            else "El circuito está completo"
        )
        return ProximoPaso(texto, s.oficina_actual, Destino.EXPEDIENTE, tiene, None)
    if paso.oficina is None:  # pagado
        return ProximoPaso(paso.texto, s.oficina_actual, Destino.EXPEDIENTE, tiene, None)
    if paso.oficina != s.oficina_actual:
        return ProximoPaso(
            f"{paso.texto}: hay que darle pase",
            s.oficina_actual,
            Destino.EXPEDIENTE,
            tiene,
            paso.oficina,
        )
    return ProximoPaso(paso.texto, paso.oficina, Destino.PEDIDO, tiene, None)
