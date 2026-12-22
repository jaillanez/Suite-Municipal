"""Reglas del pedido y la cotización (etapa 7 del circuito del expediente de compra).

Sale del expediente real 8192-D-2026: la oficina que pide arma el pedido con artículos y
cantidades; el expediente pasa a Compras, que carga hasta 6 presupuestos con el precio unitario
de cada artículo en un cuadro comparativo y adjudica POR ÍTEM al menor precio. Al pie del cuadro
queda el total adjudicado a cada proveedor.

Decisiones propuestas el 02/12/2026 (a confirmar por el municipio): el número de pedido lo da
suite-municipal, correlativo por año; si Compras no elige el menor precio de un ítem tiene que
escribir el motivo. Solo cotizan proveedores inscriptos en el registro.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID

from municipal.shared.domain.dinero import IMPORTE_MAXIMO, importe


class CompraInvalida(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class EstadoPedido(StrEnum):
    BORRADOR = "borrador"  # la oficina que pide lo está armando
    CONFIRMADO = "confirmado"  # firmado por la oficina que pide; Compras cotiza
    ADJUDICADO = "adjudicado"  # Compras cerró el cuadro comparativo


ETIQUETA_ESTADO: dict[EstadoPedido, str] = {
    EstadoPedido.BORRADOR: "En preparación",
    EstadoPedido.CONFIRMADO: "Pedido confirmado, en cotización",
    EstadoPedido.ADJUDICADO: "Adjudicado",
}

MAX_ITEMS = 200
MAX_PRESUPUESTOS = 12  # tope técnico; el municipio configura cuántos usa (6 en el cuadro real)
LARGO_DESCRIPCION = 300
LARGO_OBSERVACIONES = 2000
LARGO_MOTIVO = 1000
MINIMO_MOTIVO = 10
CANTIDAD_MAXIMA = Decimal("99999999999.999")
PRECIO_MAXIMO = Decimal("99999999999999.9999")
_CUATRO = Decimal("0.0001")
_MILES = re.compile(r"^\d{1,3}(\.\d{3})+$")
_CODIGO_ARTICULO = re.compile(r"^[A-Za-z0-9.\-/]{1,20}$")


def texto(valor: str | None) -> str:
    """Una línea: espacios repetidos y saltos se reducen a uno."""
    return " ".join((valor or "").split())


def _decimal(valor: str | Decimal | int, que: str) -> Decimal:
    if isinstance(valor, (bool, float)):
        raise CompraInvalida(f"{que.capitalize()} no es un número válido.")
    if isinstance(valor, str):
        # Acepta «1.234,56» (formato argentino) o «1234.56».
        # Formato argentino: «1.234,56» o «1.500» (punto de miles). Sin coma y sin grupos de
        # miles, el punto es decimal («1772.5», como lo manda otro sistema).
        limpio = valor.strip().replace(" ", "")
        if "," in limpio:
            limpio = limpio.replace(".", "").replace(",", ".")
        elif _MILES.match(limpio):
            limpio = limpio.replace(".", "")
        valor = limpio
    try:
        numero = Decimal(valor)
    except (InvalidOperation, ValueError) as exc:
        raise CompraInvalida(f"{que.capitalize()} no es un número válido.") from exc
    if not numero.is_finite():
        raise CompraInvalida(f"{que.capitalize()} no es un número válido.")
    return numero


def leer_cantidad(valor: str | Decimal | int) -> Decimal:
    """Cantidad pedida: mayor que cero, hasta 3 decimales (por ejemplo 2,5 kg)."""
    n = _decimal(valor, "la cantidad")
    if n <= 0 or n > CANTIDAD_MAXIMA:
        raise CompraInvalida("La cantidad tiene que ser mayor que cero.")
    if n != n.quantize(Decimal("0.001")):
        raise CompraInvalida("La cantidad admite hasta 3 decimales.")
    return n.quantize(Decimal("0.001"))


def leer_precio(valor: str | Decimal | int) -> Decimal:
    """Precio unitario: mayor que cero, hasta 4 decimales (como el cuadro comparativo real)."""
    n = _decimal(valor, "el precio")
    if n <= 0 or n > PRECIO_MAXIMO:
        raise CompraInvalida("El precio unitario tiene que ser mayor que cero.")
    if n != n.quantize(_CUATRO):
        raise CompraInvalida("El precio unitario admite hasta 4 decimales.")
    return n.quantize(_CUATRO)


def importe_linea(cantidad: Decimal, precio: Decimal) -> Decimal:
    """Cantidad × precio unitario, en pesos con 2 decimales (redondeo comercial)."""
    return importe((cantidad * precio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True, slots=True)
class Articulo:
    codigo: str
    descripcion: str
    unidad: str


def validar_articulo(codigo: str, descripcion: str, unidad: str) -> Articulo:
    c = texto(codigo).upper()
    if not _CODIGO_ARTICULO.match(c):
        raise CompraInvalida(
            "El código del artículo lleva de 1 a 20 letras, números, puntos, guiones o barras."
        )
    d = texto(descripcion)
    if not 3 <= len(d) <= 200:
        raise CompraInvalida("Escribí la descripción del artículo (de 3 a 200 caracteres).")
    u = texto(unidad)
    if not 1 <= len(u) <= 40:
        raise CompraInvalida("Escribí la unidad de medida (por ejemplo, Kilogramo o Unidad).")
    return Articulo(c, d, u)


@dataclass(frozen=True, slots=True)
class Item:
    descripcion: str
    cantidad: Decimal
    unidad: str


def validar_item(descripcion: str, cantidad: str | Decimal | int, unidad: str) -> Item:
    d = texto(descripcion)
    if not 3 <= len(d) <= LARGO_DESCRIPCION:
        raise CompraInvalida(
            f"Escribí qué se pide (de 3 a {LARGO_DESCRIPCION} caracteres), por ejemplo «Azúcar»."
        )
    u = texto(unidad)
    if not 1 <= len(u) <= 40:
        raise CompraInvalida("Escribí la unidad de medida (por ejemplo, Kilogramo o Unidad).")
    return Item(d, leer_cantidad(cantidad), u)


def validar_motivo(valor: str | None, que: str = "el motivo") -> str:
    limpio = (valor or "").strip()
    if len(limpio) < MINIMO_MOTIVO:
        raise CompraInvalida(f"Escribí {que} (al menos {MINIMO_MOTIVO} caracteres).")
    if len(limpio) > LARGO_MOTIVO:
        raise CompraInvalida(f"{que.capitalize()} no puede superar {LARGO_MOTIVO} caracteres.")
    return limpio


def exigir_estado(actual: str, *permitidos: EstadoPedido, accion: str) -> None:
    if actual not in {p.value for p in permitidos}:
        etiqueta = ETIQUETA_ESTADO[EstadoPedido(actual)].lower()
        raise CompraInvalida(f"No se puede {accion}: el pedido está {etiqueta}.")


# --- Datos del pedido --------------------------------------------------------------------------


class DatoPedido(StrEnum):
    """Datos que el municipio puede exigir para confirmar un pedido (Compras → Configuración)."""

    JUSTIFICACION = "justificacion"
    RUBRO = "rubro"
    VALOR_ESTIMADO = "valor_estimado"
    FECHA_NECESARIA = "fecha_necesaria"
    LUGAR_ENTREGA = "lugar_entrega"
    PARTIDA = "partida"


ETIQUETA_DATO: dict[DatoPedido, str] = {
    DatoPedido.JUSTIFICACION: "para qué se necesita",
    DatoPedido.RUBRO: "el rubro",
    DatoPedido.VALOR_ESTIMADO: "el valor estimado",
    DatoPedido.FECHA_NECESARIA: "para cuándo se necesita",
    DatoPedido.LUGAR_ENTREGA: "el lugar de entrega",
    DatoPedido.PARTIDA: "la partida sugerida",
}

LARGO_JUSTIFICACION = 2000
LARGO_LUGAR = 200


def validar_texto_opcional(valor: str | None, que: str, maximo: int) -> str:
    limpio = (valor or "").strip()
    if len(limpio) > maximo:
        raise CompraInvalida(f"{que.capitalize()} no puede superar {maximo} caracteres.")
    return limpio


def leer_valor_estimado(valor: str | None) -> Decimal | None:
    """Importe estimado de toda la compra; vacío = todavía no se sabe."""
    if valor is None or not valor.strip():
        return None
    n = _decimal(valor.replace("$", ""), "el valor estimado")
    if n <= 0 or n > IMPORTE_MAXIMO:
        raise CompraInvalida("El valor estimado tiene que ser mayor que cero.")
    if n != n.quantize(Decimal("0.01")):
        raise CompraInvalida("El valor estimado va con hasta 2 decimales.")
    return importe(n)


def leer_importe_buscado(valor: str | None) -> Decimal | None:
    """Extremo de un rango de importes del buscador; vacío = sin límite."""
    if valor is None or not valor.strip():
        return None
    return _decimal(valor.replace("$", ""), "el importe buscado")


def validar_fecha_necesaria(valor: date | None, fecha_pedido: date) -> date | None:
    if valor is not None and valor < fecha_pedido:
        raise CompraInvalida("La fecha en que se necesita no puede ser anterior al pedido.")
    return valor


def validar_obligatorios(valores: Iterable[str]) -> list[str]:
    """Lista de datos exigidos, sin repetir y en el orden de la pantalla."""
    pedidos = set(valores)
    if pedidos - {d.value for d in DatoPedido}:
        raise CompraInvalida("Hay un dato obligatorio que no existe.")
    return [d.value for d in DatoPedido if d.value in pedidos]


def datos_faltantes(obligatorios: Iterable[str], cargados: Mapping[str, object]) -> list[str]:
    """Etiquetas de los datos obligatorios que el pedido todavía no tiene."""
    exigidos = set(obligatorios)
    return [
        ETIQUETA_DATO[d]
        for d in DatoPedido
        if d.value in exigidos and cargados.get(d.value) in (None, "")
    ]


# --- Cuadro comparativo ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineaCuadro:
    item_id: UUID
    menor_precio: Decimal | None  # precio unitario más bajo entre los presupuestos
    con_menor_precio: tuple[UUID, ...]  # presupuestos que lo ofrecen (puede haber empate)
    importe_menor: Decimal | None  # cantidad × menor precio


@dataclass(frozen=True, slots=True)
class Cuadro:
    lineas: dict[UUID, LineaCuadro]
    total_por_presupuesto: dict[UUID, Decimal]  # lo cotizado por cada presupuesto
    total_menor_precio: Decimal  # suma de los menores precios de todos los ítems cotizados
    sin_cotizar: tuple[UUID, ...]  # ítems que ningún presupuesto cotizó


def armar_cuadro(
    items: Iterable[tuple[UUID, Decimal]],
    presupuestos: Iterable[UUID],
    precios: Mapping[tuple[UUID, UUID], Decimal],
) -> Cuadro:
    """`items`: (id, cantidad) en orden; `precios[(presupuesto, item)]` = precio unitario."""
    ids_presupuestos = list(presupuestos)
    totales = {p: Decimal("0.00") for p in ids_presupuestos}
    lineas: dict[UUID, LineaCuadro] = {}
    sin_cotizar: list[UUID] = []
    total = Decimal("0.00")
    for item_id, cantidad in items:
        ofertas = {p: precios[(p, item_id)] for p in ids_presupuestos if (p, item_id) in precios}
        for p, precio in ofertas.items():
            totales[p] += importe_linea(cantidad, precio)
        if not ofertas:
            sin_cotizar.append(item_id)
            lineas[item_id] = LineaCuadro(item_id, None, (), None)
            continue
        menor = min(ofertas.values())
        mejores = tuple(p for p in ids_presupuestos if ofertas.get(p) == menor)
        linea = importe_linea(cantidad, menor)
        total += linea
        lineas[item_id] = LineaCuadro(item_id, menor, mejores, linea)
    return Cuadro(lineas, totales, total, tuple(sin_cotizar))


@dataclass(frozen=True, slots=True)
class Eleccion:
    item_id: UUID
    presupuesto_id: UUID
    motivo: str  # vacío si se eligió el menor precio


def validar_adjudicacion(
    cuadro: Cuadro,
    elecciones: Mapping[UUID, tuple[UUID, str | None]],
    precios: Mapping[tuple[UUID, UUID], Decimal],
    desiertos: Collection[UUID] = (),
) -> list[Eleccion]:
    """Cada ítem cotizado se adjudica a un presupuesto que lo cotizó. Si no es el de menor precio,
    hace falta el motivo. Un ítem sin ninguna cotización tiene que declararse desierto: queda
    afuera y no frena al resto."""
    if set(desiertos) - set(cuadro.sin_cotizar):
        raise CompraInvalida("Solo se declara desierto un artículo que nadie cotizó.")
    if set(cuadro.sin_cotizar) - set(desiertos):
        raise CompraInvalida(
            "Hay artículos que ningún presupuesto cotizó: cargá al menos un precio para cada uno o "
            "declaralos desiertos."
        )
    resultado: list[Eleccion] = []
    for item_id, linea in cuadro.lineas.items():
        if item_id in desiertos:
            continue
        presupuesto_id, motivo = elecciones.get(item_id, (None, None))
        if presupuesto_id is None:
            presupuesto_id = linea.con_menor_precio[0]
        if (presupuesto_id, item_id) not in precios:
            raise CompraInvalida("Elegiste un presupuesto que no cotizó ese artículo.")
        if presupuesto_id in linea.con_menor_precio:
            resultado.append(Eleccion(item_id, presupuesto_id, ""))
        else:
            resultado.append(
                Eleccion(
                    item_id,
                    presupuesto_id,
                    validar_motivo(motivo, "por qué no se elige el menor precio"),
                )
            )
    if not resultado:
        raise CompraInvalida("Nadie cotizó ningún artículo: no hay qué adjudicar.")
    return resultado


def total_por_proveedor(
    elecciones: Iterable[Eleccion],
    cantidades: Mapping[UUID, Decimal],
    precios: Mapping[tuple[UUID, UUID], Decimal],
) -> dict[UUID, Decimal]:
    """Total adjudicado a cada presupuesto (el pie del cuadro comparativo)."""
    totales: dict[UUID, Decimal] = {}
    for e in elecciones:
        linea = importe_linea(cantidades[e.item_id], precios[(e.presupuesto_id, e.item_id)])
        totales[e.presupuesto_id] = totales.get(e.presupuesto_id, Decimal("0.00")) + linea
    return totales
