"""Flujos por tipo de trámite: el recorrido de oficinas de un expediente y qué tiene que estar hecho
para pasar de una a la siguiente.

Plan aprobado el 11/12/2026: cada expediente puede tener un tipo de trámite (Compra, Pago…); cada
tipo tiene un flujo ordenado de pasos (oficina, qué hace y requisitos). El pase va solo a la oficina
que sigue y no sale si falta un requisito; para volver atrás se usa «Devolver», con motivo. Cada
expediente queda atado a la versión del flujo con la que empezó.

Solo se ofrecen requisitos que el sistema puede comprobar por sí mismo, sin que nadie tilde nada a
mano: actuaciones de la oficina, aprobaciones y lo que ya registran Compras, Gasto y Tesorería.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido


class Requisito(StrEnum):
    ACTUACION = "actuacion"  # la oficina agregó una actuación mientras tiene el expediente
    ADJUNTO = "adjunto"  # ...una actuación con archivo adjunto
    APROBACION = "aprobacion"  # hay una aprobación de una oficina determinada (lleva `oficina`)
    # Lo que ya registran los módulos, en el orden del circuito de compra (Expte 8192-D-2026).
    PEDIDO_CONFIRMADO = "pedido_confirmado"
    COMPRA_ADJUDICADA = "compra_adjudicada"
    PREVENTIVA = "preventiva"
    FACTIBILIDAD = "factibilidad"
    INTERVENCION_PREVENTIVA = "intervencion_preventiva"
    DICTAMEN = "dictamen"
    DECRETO = "decreto"
    REMITO = "remito"
    FACTURAS = "facturas"
    COMPROMISO = "compromiso"
    ORDEN_PAGO = "orden_pago"
    INTERVENCION_CONCOMITANTE = "intervencion_concomitante"
    PAGADO = "pagado"


# Hitos de los módulos, en el orden en que se cumplen. Si uno está hecho, los anteriores también.
HITOS: tuple[Requisito, ...] = (
    Requisito.PEDIDO_CONFIRMADO,
    Requisito.COMPRA_ADJUDICADA,
    Requisito.PREVENTIVA,
    Requisito.FACTIBILIDAD,
    Requisito.INTERVENCION_PREVENTIVA,
    Requisito.DICTAMEN,
    Requisito.DECRETO,
    Requisito.REMITO,
    Requisito.FACTURAS,
    Requisito.COMPROMISO,
    Requisito.ORDEN_PAGO,
    Requisito.INTERVENCION_CONCOMITANTE,
    Requisito.PAGADO,
)

# Cómo se lee cada requisito en la pantalla: cumplido y faltante. {oficina} = nombre de la oficina.
ETIQUETA_REQUISITO: dict[Requisito, tuple[str, str]] = {
    Requisito.ACTUACION: (
        "La oficina agregó una actuación",
        "Falta que {oficina} agregue una actuación",
    ),
    Requisito.ADJUNTO: (
        "La oficina agregó una actuación con archivo adjunto",
        "Falta que {oficina} agregue una actuación con archivo adjunto",
    ),
    Requisito.APROBACION: (
        "Tiene la aprobación de {oficina}",
        "Falta la aprobación de {oficina}",
    ),
    Requisito.PEDIDO_CONFIRMADO: ("Pedido de compra confirmado", "Falta confirmar el pedido"),
    Requisito.COMPRA_ADJUDICADA: (
        "Compra adjudicada (cuadro comparativo)",
        "Faltan los presupuestos y el cuadro comparativo",
    ),
    Requisito.PREVENTIVA: ("Imputación preventiva emitida", "Falta la imputación preventiva"),
    Requisito.FACTIBILIDAD: (
        "Factibilidad financiera registrada",
        "Falta la factibilidad financiera",
    ),
    Requisito.INTERVENCION_PREVENTIVA: (
        "Intervención preventiva registrada",
        "Falta la intervención preventiva",
    ),
    Requisito.DICTAMEN: ("Dictamen registrado", "Falta el dictamen"),
    Requisito.DECRETO: ("Decreto registrado", "Falta registrar el decreto"),
    Requisito.REMITO: ("Remito conformado", "Falta el remito conformado"),
    Requisito.FACTURAS: ("Facturas cargadas", "Faltan las facturas"),
    Requisito.COMPROMISO: ("Compromiso de gastos registrado", "Falta el compromiso de gastos"),
    Requisito.ORDEN_PAGO: ("Orden de pago emitida", "Falta la orden de pago"),
    Requisito.INTERVENCION_CONCOMITANTE: (
        "Intervención concomitante registrada",
        "Falta la intervención concomitante",
    ),
    Requisito.PAGADO: ("Pagado con recibo", "Falta pagar y cargar los recibos"),
}

LARGO_TAREA = 200
MAX_PASOS = 40
_CODIGO_TIPO_LARGO = 12


@dataclass(frozen=True, slots=True)
class Condicion:
    """Un requisito de un paso. `oficina` solo para la aprobación."""

    requisito: Requisito
    oficina: str | None = None

    def a_json(self) -> dict[str, Any]:
        datos: dict[str, Any] = {"requisito": self.requisito.value}
        if self.oficina:
            datos["oficina"] = self.oficina
        return datos


@dataclass(frozen=True, slots=True)
class PasoFlujo:
    """Un paso del flujo. `oficina` None = la oficina que inicia el expediente."""

    orden: int
    oficina: str | None
    tarea: str
    condiciones: tuple[Condicion, ...] = ()
    plazo_dias: int | None = None  # días hábiles; None = sin plazo


def leer_condiciones(datos: Sequence[Mapping[str, Any]]) -> tuple[Condicion, ...]:
    """Requisitos guardados en la base (JSON) a objetos. Valida claves y aprobaciones."""
    resultado: list[Condicion] = []
    for d in datos:
        try:
            req = Requisito(str(d.get("requisito", "")))
        except ValueError as exc:
            raise ExpedienteInvalido(f"Requisito desconocido: {d.get('requisito')!r}.") from exc
        oficina = d.get("oficina")
        if req == Requisito.APROBACION:
            if not oficina:
                raise ExpedienteInvalido("La aprobación tiene que decir de qué oficina es.")
            resultado.append(Condicion(req, str(oficina)))
        else:
            resultado.append(Condicion(req))
    return tuple(resultado)


def oficina_del_paso(paso: PasoFlujo, iniciadora: str) -> str:
    return paso.oficina or iniciadora


@dataclass(frozen=True, slots=True)
class Hechos:
    """Lo que el expediente ya tiene, para comprobar requisitos.

    - `hitos`: lo cumplido en Compras, Gasto y Tesorería.
    - `aprobaciones`: oficinas que registraron una aprobación en el expediente.
    - `actuaciones_aqui` / `adjuntos_aqui`: actuaciones (y con archivo) que agregó la oficina actual
      desde que recibió el expediente por última vez.
    """

    hitos: frozenset[Requisito] = frozenset()
    aprobaciones: frozenset[str] = frozenset()
    actuaciones_aqui: int = 0
    adjuntos_aqui: int = 0


def hitos_hasta(primero_faltante: Requisito | None, hay_pedido: bool) -> frozenset[Requisito]:
    """Hitos cumplidos según el primero que falta (None = todos cumplidos). Sin pedido, ninguno."""
    if not hay_pedido:
        return frozenset()
    if primero_faltante is None:
        return frozenset(HITOS)
    return frozenset(HITOS[: HITOS.index(primero_faltante)])


def cumple(c: Condicion, h: Hechos) -> bool:
    if c.requisito == Requisito.ACTUACION:
        return h.actuaciones_aqui > 0
    if c.requisito == Requisito.ADJUNTO:
        return h.adjuntos_aqui > 0
    if c.requisito == Requisito.APROBACION:
        return c.oficina in h.aprobaciones
    return c.requisito in h.hitos


def texto_requisito(
    c: Condicion, nombre: Mapping[str, str], oficina_actual: str, cumplido: bool
) -> str:
    plantilla = ETIQUETA_REQUISITO[c.requisito][0 if cumplido else 1]
    cod = c.oficina or oficina_actual
    return plantilla.format(oficina=nombre.get(cod, cod))


# --- Dónde está y adónde va -------------------------------------------------------------------


def paso_inicial(pasos: Sequence[PasoFlujo], oficina: str, iniciadora: str) -> int:
    """Primer paso que corresponde a la oficina donde está el expediente al asignarle el tipo."""
    for p in pasos:
        if oficina_del_paso(p, iniciadora) == oficina:
            return p.orden
    raise ExpedienteInvalido("La oficina que tiene el expediente no forma parte de este flujo.")


def _paso(pasos: Sequence[PasoFlujo], orden: int) -> PasoFlujo:
    for p in pasos:
        if p.orden == orden:
            return p
    raise ExpedienteInvalido("El paso del flujo no existe.")


@dataclass(frozen=True, slots=True)
class Avance:
    """Hacia dónde sigue el expediente desde el paso actual.

    `destino` es el paso al que se da el pase (None si ya es el último). `a_cumplir` son los pasos
    cuyos requisitos tienen que estar hechos antes: el actual y los siguientes de la misma oficina
    (por ejemplo, si Intendencia inicia una compra, su nota y su aprobación van juntas).
    """

    destino: PasoFlujo | None
    a_cumplir: tuple[PasoFlujo, ...]


def avance(pasos: Sequence[PasoFlujo], actual: int, iniciadora: str) -> Avance:
    ordenados = sorted(pasos, key=lambda p: p.orden)
    paso = _paso(ordenados, actual)
    aqui = oficina_del_paso(paso, iniciadora)
    a_cumplir = [paso]
    for p in ordenados:
        if p.orden <= actual:
            continue
        if oficina_del_paso(p, iniciadora) != aqui:
            return Avance(p, tuple(a_cumplir))
        a_cumplir.append(p)
    return Avance(None, tuple(a_cumplir))


def faltantes(a: Avance, h: Hechos) -> list[Condicion]:
    vistos: set[Condicion] = set()
    resultado: list[Condicion] = []
    for p in a.a_cumplir:
        for c in p.condiciones:
            if c not in vistos and not cumple(c, h):
                vistos.add(c)
                resultado.append(c)
    return resultado


def devoluciones(pasos: Sequence[PasoFlujo], actual: int, iniciadora: str) -> list[PasoFlujo]:
    """Oficinas anteriores del flujo a las que se puede devolver (la última vez que aparece cada
    una antes del paso actual), de la más reciente a la más antigua. Sin la oficina actual."""
    ordenados = sorted(pasos, key=lambda p: p.orden, reverse=True)
    aqui = oficina_del_paso(_paso(ordenados, actual), iniciadora)
    vistas: set[str] = {aqui}
    resultado: list[PasoFlujo] = []
    for p in ordenados:
        if p.orden >= actual:
            continue
        of = oficina_del_paso(p, iniciadora)
        if of not in vistas:
            vistas.add(of)
            resultado.append(p)
    return resultado


def exigir_pase_del_flujo(
    a: Avance, destino: str, iniciadora: str, h: Hechos, nombre: Mapping[str, str], aqui: str
) -> PasoFlujo:
    """El pase de un expediente con flujo: solo a la oficina que sigue y con los requisitos
    hechos. Devuelve el paso de destino. El mensaje dice exactamente qué falta."""
    if a.destino is None:
        raise ExpedienteInvalido(
            "Es el último paso del flujo: no corresponde otro pase. Si terminó, archivalo."
        )
    sigue = oficina_del_paso(a.destino, iniciadora)
    if destino != sigue:
        raise ExpedienteInvalido(
            f"Según el flujo, el pase es a {nombre.get(sigue, sigue)}. "
            "Para volver a una oficina anterior, usá «Devolver»."
        )
    falta = faltantes(a, h)
    if falta:
        detalle = "; ".join(texto_requisito(c, nombre, aqui, False) for c in falta)
        raise ExpedienteInvalido(f"Todavía no se puede dar el pase. {detalle}.")
    return a.destino


# --- Validación de un flujo (al cargarlo o cambiarlo) -------------------------------------------


def validar_tipo(codigo: str, nombre: str) -> tuple[str, str]:
    cod = "".join(codigo.split()).upper()
    if not (2 <= len(cod) <= _CODIGO_TIPO_LARGO and cod.isalnum()):
        raise ExpedienteInvalido("El código del tipo son de 2 a 12 letras o números, sin espacios.")
    nom = " ".join(nombre.split())
    if not 3 <= len(nom) <= 80:
        raise ExpedienteInvalido("El nombre del tipo debe tener entre 3 y 80 caracteres.")
    return cod, nom


def validar_flujo(pasos: Sequence[PasoFlujo], oficinas_activas: frozenset[str]) -> None:
    """Errores que impiden guardar un flujo: sin pasos, oficinas inactivas, pasos seguidos de la
    misma oficina sin nada en el medio, o una aprobación que ninguna oficina del flujo puede dar
    antes de ese paso."""
    if not pasos:
        raise ExpedienteInvalido("El flujo necesita al menos un paso.")
    if len(pasos) > MAX_PASOS:
        raise ExpedienteInvalido(f"Un flujo puede tener hasta {MAX_PASOS} pasos.")
    ordenes = [p.orden for p in pasos]
    if ordenes != list(range(1, len(pasos) + 1)):
        raise ExpedienteInvalido("Los pasos tienen que estar numerados 1, 2, 3… sin saltos.")
    previas: set[str | None] = set()
    for p in pasos:
        if p.oficina is not None and p.oficina not in oficinas_activas:
            raise ExpedienteInvalido(f"Paso {p.orden}: la oficina {p.oficina} no está activa.")
        if p.oficina is None and p.orden != 1:
            raise ExpedienteInvalido("«Oficina que inicia» solo puede ser el primer paso.")
        if not 1 <= len(p.tarea.strip()) <= LARGO_TAREA:
            raise ExpedienteInvalido(
                f"Paso {p.orden}: escribí qué hace la oficina (hasta {LARGO_TAREA} caracteres)."
            )
        previas.add(p.oficina)
        for c in p.condiciones:
            if c.requisito == Requisito.APROBACION and c.oficina not in previas:
                raise ExpedienteInvalido(
                    f"Paso {p.orden}: la aprobación de {c.oficina} no la puede dar ninguna "
                    "oficina hasta ese paso."
                )
