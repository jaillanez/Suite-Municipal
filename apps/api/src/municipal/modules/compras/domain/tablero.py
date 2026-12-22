"""En qué anda cada compra, para la bandeja de Compras.

Traduce el paso del circuito (el mismo que muestra el expediente) a unos pocos grupos de trabajo.
Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from enum import StrEnum

from .reglas import EstadoPedido


class Grupo(StrEnum):
    PREPARACION = "preparacion"
    EN_CAMINO = "en_camino"
    PARA_COTIZAR = "para_cotizar"
    COTIZANDO = "cotizando"
    AUTORIZACION = "autorizacion"
    ORDEN_COMPRA = "orden_compra"
    RECEPCION = "recepcion"
    FACTURAS = "facturas"
    PAGO = "pago"
    TERMINADA = "terminada"


ETIQUETA_GRUPO: dict[Grupo, str] = {
    Grupo.PREPARACION: "En preparación",
    Grupo.EN_CAMINO: "Camino a Compras",
    Grupo.PARA_COTIZAR: "Para cotizar",
    Grupo.COTIZANDO: "Cotizando",
    Grupo.AUTORIZACION: "En autorización",
    Grupo.ORDEN_COMPRA: "Para hacer la orden",
    Grupo.RECEPCION: "Esperando la entrega",
    Grupo.FACTURAS: "Para cargar facturas",
    Grupo.PAGO: "En pago",
    Grupo.TERMINADA: "Terminadas",
}

_POR_ETAPA: dict[str, Grupo] = {
    "preventiva": Grupo.AUTORIZACION,
    "auditoria": Grupo.AUTORIZACION,
    "dictamen": Grupo.AUTORIZACION,
    "decreto": Grupo.AUTORIZACION,
    "compromiso": Grupo.PAGO,
    "orden": Grupo.PAGO,
    "pago": Grupo.PAGO,
}


def grupo(
    *,
    estado: str,
    en_compras: bool,
    hay_presupuestos: bool,
    etapa: str | None,
    ejecucion: str | None,
    archivado: bool,
) -> Grupo:
    """`etapa` es la del circuito (None: ya no falta nada) y `ejecucion`, lo que falta entre la
    orden de compra y el compromiso. Un expediente archivado no espera a nadie: está terminado."""
    if archivado:
        return Grupo.TERMINADA
    if estado == EstadoPedido.BORRADOR:
        return Grupo.PREPARACION
    if estado == EstadoPedido.CONFIRMADO:
        if hay_presupuestos:
            return Grupo.COTIZANDO
        return Grupo.PARA_COTIZAR if en_compras else Grupo.EN_CAMINO
    if etapa is None:
        return Grupo.TERMINADA
    if etapa == "recepcion":
        if ejecucion == "orden_compra":
            return Grupo.ORDEN_COMPRA
        return Grupo.FACTURAS if ejecucion == "facturas" else Grupo.RECEPCION
    return _POR_ETAPA[etapa]


def demorado(grupo_actual: Grupo, dias: int, limite: int | None) -> bool:
    """`limite` sale de la configuración («avisar a los N días»); None = no avisar."""
    return limite is not None and grupo_actual != Grupo.TERMINADA and dias >= limite
