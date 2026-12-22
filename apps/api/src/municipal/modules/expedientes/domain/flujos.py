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
    ORDEN_COMPRA = "orden_compra"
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
    Requisito.ORDEN_COMPRA,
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
    Requisito.ORDEN_COMPRA: ("Orden de compra emitida", "Falta la orden de compra"),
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


class Clase(StrEnum):
    """Qué es cada caja del diagrama."""

    INICIO = "inicio"
    PASO = "paso"  # una oficina hace algo
    DECISION = "decision"  # una pregunta con salidas («Sí», «No»…)
    FIN = "fin"


@dataclass(frozen=True, slots=True)
class PasoFlujo:
    """Una caja del recorrido. En un paso, `oficina` None = la oficina que inicia el expediente.
    En una decisión, `tarea` es la pregunta. `x`, `y`: dónde está dibujada."""

    orden: int
    oficina: str | None
    tarea: str
    condiciones: tuple[Condicion, ...] = ()
    plazo_dias: int | None = None  # días hábiles; None = sin plazo
    clase: Clase = Clase.PASO
    x: int | None = None
    y: int | None = None


@dataclass(frozen=True, slots=True)
class Flecha:
    desde: int
    hacia: int
    etiqueta: str = ""  # la respuesta, en las que salen de una decisión


@dataclass(frozen=True, slots=True)
class Recorrido:
    """Cajas y flechas. Sin flechas, los pasos se siguen por número (recorridos en fila)."""

    nodos: tuple[PasoFlujo, ...]
    flechas: tuple[Flecha, ...] = ()

    def __post_init__(self) -> None:
        if not self.flechas:
            pasos = sorted((n for n in self.nodos if n.clase == Clase.PASO), key=lambda p: p.orden)
            fila = tuple(Flecha(a.orden, b.orden) for a, b in zip(pasos, pasos[1:], strict=False))
            object.__setattr__(self, "flechas", fila)

    def nodo(self, orden: int) -> PasoFlujo | None:
        return next((n for n in self.nodos if n.orden == orden), None)

    def salidas(self, orden: int) -> list[Flecha]:
        return [f for f in self.flechas if f.desde == orden]

    def entradas(self, orden: int) -> list[Flecha]:
        return [f for f in self.flechas if f.hacia == orden]

    def pasos(self) -> list[PasoFlujo]:
        return [n for n in self.nodos if n.clase == Clase.PASO]

    def en_orden(self) -> list[PasoFlujo]:
        """Las cajas en orden de lectura: desde el inicio siguiendo las flechas; al final, las que
        no se alcanzan. Sin inicio, se empieza por el paso de número más bajo."""
        inicios = [n for n in self.nodos if n.clase == Clase.INICIO]
        if not inicios:
            inicios = sorted(self.pasos(), key=lambda p: p.orden)[:1]
        vistos: list[int] = []
        frente = [n.orden for n in inicios]
        while frente:
            sig: list[int] = []
            for o in frente:
                if o in vistos:
                    continue
                vistos.append(o)
                sig.extend(f.hacia for f in self.salidas(o) if f.hacia not in vistos)
            frente = sig
        resto = sorted(n.orden for n in self.nodos if n.orden not in vistos)
        return [n for o in [*vistos, *resto] if (n := self.nodo(o)) is not None]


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
#
# Desde el 13/12/2026 un recorrido es un diagrama: inicio, pasos (oficinas), decisiones con salidas
# «Sí»/«No» (o las que se escriban) y fin, unidos por flechas. La decisión la contesta la oficina
# que da el pase, al elegir a qué rama va. Un recorrido sin flechas (los cargados antes) se lee
# como una fila: cada paso sigue al de número siguiente.


def _recorrido(r: Recorrido | Sequence[PasoFlujo]) -> Recorrido:
    return r if isinstance(r, Recorrido) else Recorrido(tuple(r))


def _paso(r: Recorrido | Sequence[PasoFlujo], orden: int) -> PasoFlujo:
    nodo = _recorrido(r).nodo(orden)
    if nodo is None:
        raise ExpedienteInvalido("El paso del flujo no existe.")
    return nodo


def paso_inicial(r: Recorrido | Sequence[PasoFlujo], oficina: str, iniciadora: str) -> int:
    """Primer paso que corresponde a la oficina donde está el expediente al asignarle el tipo."""
    for p in _recorrido(r).en_orden():
        if p.clase == Clase.PASO and oficina_del_paso(p, iniciadora) == oficina:
            return p.orden
    raise ExpedienteInvalido("La oficina que tiene el expediente no forma parte de este flujo.")


@dataclass(frozen=True, slots=True)
class Opcion:
    """Un camino posible desde la oficina actual.

    `respuestas`: lo contestado en las decisiones del camino ((pregunta, respuesta), …).
    `destino`: el paso de otra oficina al que se da el pase (None = termina el recorrido).
    `extra`: pasos de la misma oficina que hay después de una decisión: sus requisitos se piden
    solo si se elige este camino.
    """

    respuestas: tuple[tuple[str, str], ...]
    destino: PasoFlujo | None
    extra: tuple[PasoFlujo, ...] = ()

    def texto_respuestas(self) -> str:
        return "; ".join(f"{p} {r}" for p, r in self.respuestas)


@dataclass(frozen=True, slots=True)
class Avance:
    """Hacia dónde sigue el expediente desde el paso actual.

    `a_cumplir` son los pasos cuyos requisitos tienen que estar hechos sí o sí: el actual y los
    siguientes de la misma oficina antes de cualquier decisión (por ejemplo, si Intendencia inicia
    una compra, su nota y su aprobación van juntas). `opciones` son los caminos posibles; sin
    decisiones hay uno solo.
    """

    a_cumplir: tuple[PasoFlujo, ...]
    opciones: tuple[Opcion, ...]

    @property
    def destino(self) -> PasoFlujo | None:
        """El paso al que sigue cuando hay un solo camino (None si termina o si hay que elegir)."""
        destinos = {o.destino.orden for o in self.opciones if o.destino is not None}
        if len(destinos) == 1:
            return next(o.destino for o in self.opciones if o.destino is not None)
        return None

    @property
    def termina(self) -> bool:
        """Todos los caminos terminan el recorrido: no hay otro pase."""
        return all(o.destino is None for o in self.opciones)

    @property
    def hay_decision(self) -> bool:
        return any(o.respuestas for o in self.opciones)


def avance(r: Recorrido | Sequence[PasoFlujo], actual: int, iniciadora: str) -> Avance:
    rec = _recorrido(r)
    paso = _paso(rec, actual)
    aqui = oficina_del_paso(paso, iniciadora)
    a_cumplir = [paso]
    vistos = {paso.orden}
    n = paso
    while True:
        salidas = rec.salidas(n.orden)
        if len(salidas) != 1:
            break
        sig = rec.nodo(salidas[0].hacia)
        if (
            sig is None
            or sig.clase != Clase.PASO
            or sig.orden in vistos
            or oficina_del_paso(sig, iniciadora) != aqui
        ):
            break
        a_cumplir.append(sig)
        vistos.add(sig.orden)
        n = sig

    opciones: list[Opcion] = []

    def seguir(
        orden: int,
        resp: tuple[tuple[str, str], ...],
        extra: tuple[PasoFlujo, ...],
        camino: set[int],
    ) -> None:
        nodo = rec.nodo(orden)
        if nodo is None or nodo.clase == Clase.FIN:
            opciones.append(Opcion(resp, None, extra))
            return
        if orden in camino:  # vuelta sin pasar por otra oficina: no es un camino
            return
        camino = camino | {orden}
        if nodo.clase == Clase.DECISION:
            for f in rec.salidas(orden):
                seguir(f.hacia, (*resp, (nodo.tarea, f.etiqueta)), extra, camino)
            return
        if nodo.clase == Clase.PASO and oficina_del_paso(nodo, iniciadora) != aqui:
            opciones.append(Opcion(resp, nodo, extra))
            return
        if nodo.clase == Clase.PASO and orden not in vistos:
            extra = (*extra, nodo)
        salidas = rec.salidas(orden)
        if not salidas:
            opciones.append(Opcion(resp, None, extra))
        for f in salidas:
            seguir(f.hacia, resp, extra, camino)

    salidas = rec.salidas(n.orden)
    if not salidas:
        opciones.append(Opcion((), None))
    for f in salidas:
        seguir(f.hacia, (), (), set(vistos))
    unicas: list[Opcion] = []
    for o in opciones:
        if o not in unicas:
            unicas.append(o)
    return Avance(tuple(a_cumplir), tuple(unicas))


def condiciones_de(a: Avance, opcion: Opcion | None = None) -> list[Condicion]:
    pasos = list(a.a_cumplir) + (list(opcion.extra) if opcion else [])
    return [c for p in pasos for c in p.condiciones]


def faltantes(a: Avance, h: Hechos, opcion: Opcion | None = None) -> list[Condicion]:
    vistos: set[Condicion] = set()
    resultado: list[Condicion] = []
    for c in condiciones_de(a, opcion):
        if c not in vistos and not cumple(c, h):
            vistos.add(c)
            resultado.append(c)
    return resultado


def anteriores(r: Recorrido | Sequence[PasoFlujo], actual: int) -> list[PasoFlujo]:
    """Pasos desde los que se puede llegar al actual, del más cercano al más lejano."""
    rec = _recorrido(r)
    vistos = {actual}
    frente = [actual]
    resultado: list[PasoFlujo] = []
    while frente:
        siguiente: list[int] = []
        for orden in frente:
            for f in rec.entradas(orden):
                if f.desde in vistos:
                    continue
                vistos.add(f.desde)
                siguiente.append(f.desde)
                nodo = rec.nodo(f.desde)
                if nodo is not None and nodo.clase == Clase.PASO:
                    resultado.append(nodo)
        frente = sorted(siguiente, reverse=True)
    return resultado


def devoluciones(
    r: Recorrido | Sequence[PasoFlujo],
    actual: int,
    iniciadora: str,
    visitadas: frozenset[str] | None = None,
) -> list[PasoFlujo]:
    """Oficinas anteriores del flujo a las que se puede devolver (la más cercana de cada una antes
    del paso actual), de la más reciente a la más antigua. Sin la oficina actual. Con
    `visitadas`, solo las oficinas por donde pasó de verdad (en una decisión pudo ir por otra
    rama)."""
    aqui = oficina_del_paso(_paso(r, actual), iniciadora)
    vistas: set[str] = {aqui}
    resultado: list[PasoFlujo] = []
    for p in anteriores(r, actual):
        of = oficina_del_paso(p, iniciadora)
        if visitadas is not None and of not in visitadas:
            continue
        if of not in vistas:
            vistas.add(of)
            resultado.append(p)
    return resultado


def elegir_opcion(
    a: Avance,
    destino: str,
    iniciadora: str,
    nombre: Mapping[str, str],
    paso_destino: int | None = None,
) -> Opcion:
    """El camino que corresponde al pase pedido. Si hay una decisión y la oficina no alcanza para
    saber la respuesta, hay que elegir el paso de destino."""
    if a.termina:
        raise ExpedienteInvalido(
            "Es el último paso del flujo: no corresponde otro pase. Si terminó, archivalo."
        )
    posibles = [
        o
        for o in a.opciones
        if o.destino is not None and oficina_del_paso(o.destino, iniciadora) == destino
    ]
    if paso_destino is not None:
        posibles = [
            o for o in posibles if o.destino is not None and o.destino.orden == paso_destino
        ]
    if not posibles:
        oficinas: list[str] = []
        for o in a.opciones:
            if o.destino is not None:
                of = nombre.get(
                    oficina_del_paso(o.destino, iniciadora), oficina_del_paso(o.destino, iniciadora)
                )
                if of not in oficinas:
                    oficinas.append(of)
        lista = " o ".join(oficinas)
        raise ExpedienteInvalido(
            f"Según el flujo, el pase es a {lista}. "
            "Para volver a una oficina anterior, usá «Devolver»."
        )
    if len({o.destino.orden for o in posibles if o.destino is not None}) > 1:
        raise ExpedienteInvalido(
            "Según la respuesta de la decisión, el pase puede ir a distintos pasos de esa oficina: "
            "elegí la respuesta."
        )
    return posibles[0]


def exigir_pase_del_flujo(
    a: Avance,
    destino: str,
    iniciadora: str,
    h: Hechos,
    nombre: Mapping[str, str],
    aqui: str,
    paso_destino: int | None = None,
) -> PasoFlujo:
    """El pase de un expediente con flujo: solo a la oficina que sigue (o a la de la rama elegida
    en una decisión) y con los requisitos hechos. Devuelve el paso de destino. El mensaje dice
    exactamente qué falta."""
    return exigir_opcion(a, destino, iniciadora, h, nombre, aqui, paso_destino).destino  # type: ignore[return-value]


def exigir_opcion(
    a: Avance,
    destino: str,
    iniciadora: str,
    h: Hechos,
    nombre: Mapping[str, str],
    aqui: str,
    paso_destino: int | None = None,
) -> Opcion:
    opcion = elegir_opcion(a, destino, iniciadora, nombre, paso_destino)
    falta = faltantes(a, h, opcion)
    if falta:
        detalle = "; ".join(texto_requisito(c, nombre, aqui, False) for c in falta)
        raise ExpedienteInvalido(f"Todavía no se puede dar el pase. {detalle}.")
    return opcion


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


MAX_CAJAS = 80
LARGO_RESPUESTA = 40
_INICIA = "\x00inicia"  # marcador de «la oficina que inicia» al validar


def _nombre_caja(n: PasoFlujo) -> str:
    if n.clase == Clase.DECISION:
        return f"la decisión «{n.tarea}»"
    if n.clase == Clase.INICIO:
        return "el inicio"
    if n.clase == Clase.FIN:
        return "el fin"
    return f"el paso «{n.tarea}»"


def _a_caja(n: PasoFlujo) -> str:
    if n.clase == Clase.DECISION:
        return f"a la decisión «{n.tarea}»"
    if n.clase == Clase.FIN:
        return "al fin"
    return f"al paso «{n.tarea}»"


def validar_recorrido(r: Recorrido, oficinas_activas: frozenset[str]) -> None:
    """Errores que impiden guardar un recorrido dibujado. Los mensajes dicen qué caja corregir."""
    nodos = r.nodos
    if len(nodos) > MAX_CAJAS:
        raise ExpedienteInvalido(f"Un recorrido puede tener hasta {MAX_CAJAS} cajas.")
    ordenes = [n.orden for n in nodos]
    if len(set(ordenes)) != len(ordenes) or any(not 1 <= o <= 9999 for o in ordenes):
        raise ExpedienteInvalido("Hay cajas repetidas en el recorrido. Actualizá la pantalla.")
    inicios = [n for n in nodos if n.clase == Clase.INICIO]
    if len(inicios) != 1:
        raise ExpedienteInvalido("El recorrido tiene que tener un solo «Inicio».")
    if not any(n.clase == Clase.FIN for n in nodos):
        raise ExpedienteInvalido("Falta el «Fin» del recorrido.")
    pasos = r.pasos()
    if not pasos:
        raise ExpedienteInvalido("El recorrido necesita al menos un paso con una oficina.")
    if len(pasos) > MAX_PASOS:
        raise ExpedienteInvalido(f"Un recorrido puede tener hasta {MAX_PASOS} pasos.")
    pares: set[tuple[int, int]] = set()
    for f in r.flechas:
        if r.nodo(f.desde) is None or r.nodo(f.hacia) is None:
            raise ExpedienteInvalido("Hay una flecha que no une dos cajas. Actualizá la pantalla.")
        if f.desde == f.hacia:
            raise ExpedienteInvalido("Una flecha no puede volver a la misma caja.")
        if (f.desde, f.hacia) in pares:
            raise ExpedienteInvalido("Hay dos flechas iguales entre las mismas cajas.")
        pares.add((f.desde, f.hacia))

    for n in nodos:
        salen, entran = r.salidas(n.orden), r.entradas(n.orden)
        nombre = _nombre_caja(n)
        if n.clase != Clase.PASO and (n.condiciones or n.plazo_dias is not None):
            raise ExpedienteInvalido(f"Solo los pasos llevan requisitos y plazo ({nombre}).")
        if n.clase == Clase.INICIO:
            if entran:
                raise ExpedienteInvalido("Ninguna flecha puede llegar al «Inicio».")
            if len(salen) != 1:
                raise ExpedienteInvalido("Del «Inicio» tiene que salir una sola flecha.")
        elif n.clase == Clase.FIN:
            if salen:
                raise ExpedienteInvalido("Del «Fin» no sale ninguna flecha.")
            if not entran:
                raise ExpedienteInvalido("Hay un «Fin» al que no llega ninguna flecha.")
        elif n.clase == Clase.PASO:
            if not 1 <= len(n.tarea.strip()) <= LARGO_TAREA:
                raise ExpedienteInvalido(
                    f"Hay un paso sin descripción: escribí qué hace la oficina "
                    f"(hasta {LARGO_TAREA} caracteres)."
                )
            if n.oficina is not None and n.oficina not in oficinas_activas:
                raise ExpedienteInvalido(f"En {nombre}, la oficina {n.oficina} no está activa.")
            if len(salen) != 1:
                raise ExpedienteInvalido(
                    f"Del paso «{n.tarea}» tiene que salir una sola flecha. "
                    "Para elegir entre caminos, usá una decisión."
                )
        else:
            if not 3 <= len(n.tarea.strip()) <= LARGO_TAREA:
                raise ExpedienteInvalido("Escribí la pregunta de cada decisión.")
            if len(salen) < 2:
                raise ExpedienteInvalido(
                    f"De la decisión «{n.tarea}» tienen que salir al menos dos flechas "
                    "(por ejemplo, Sí y No)."
                )
            vistas: set[str] = set()
            for f in salen:
                etiqueta = " ".join(f.etiqueta.split())
                if not 1 <= len(etiqueta) <= LARGO_RESPUESTA:
                    raise ExpedienteInvalido(
                        f"Cada flecha que sale de {nombre} lleva su respuesta "
                        "(por ejemplo, Sí o No)."
                    )
                if etiqueta.lower() in vistas:
                    raise ExpedienteInvalido(f"En {nombre} hay dos respuestas iguales.")
                vistas.add(etiqueta.lower())

    alcanzables = _alcanzables(r, inicios[0].orden)
    for n in nodos:
        if n.orden not in alcanzables:
            raise ExpedienteInvalido(f"No se llega {_a_caja(n)} desde el «Inicio».")
    for n in nodos:
        if n.clase != Clase.FIN and not any(
            r.nodo(o) is not None and r.nodo(o).clase == Clase.FIN  # type: ignore[union-attr]
            for o in _alcanzables(r, n.orden)
        ):
            raise ExpedienteInvalido(f"Desde {_nombre_caja(n)} no se llega a ningún «Fin».")

    for p in pasos:
        antes = {q.oficina for q in anteriores(r, p.orden)} | {p.oficina}
        for c in p.condiciones:
            if c.requisito == Requisito.APROBACION and c.oficina not in antes:
                raise ExpedienteInvalido(
                    f"En el paso «{p.tarea}», la aprobación de {c.oficina} no la puede dar "
                    "ninguna oficina antes de ese paso."
                )
        if not avance(r, p.orden, _INICIA).opciones:
            raise ExpedienteInvalido(
                f"Después del paso «{p.tarea}» el recorrido da vueltas sin pasar a otra oficina."
            )


def _alcanzables(r: Recorrido, desde: int) -> set[int]:
    vistos = {desde}
    frente = [desde]
    while frente:
        sig: list[int] = []
        for o in frente:
            for f in r.salidas(o):
                if f.hacia not in vistos:
                    vistos.add(f.hacia)
                    sig.append(f.hacia)
        frente = sig
    return vistos
