"""Texto con formato de una nota (actuación): lo que escribe el editor de la pantalla.

El editor manda HTML. Acá se LEE con una lista cerrada de lo permitido y se descarta todo lo demás
(scripts, estilos, enlaces, imágenes, atributos): el resultado es una lista de bloques con su
formato, y a partir de ella se arman, siempre del mismo modo, el HTML que se guarda, el texto plano
(búsqueda, asistente, huella) y las salidas en PDF y Word.

Permitido: párrafos con alineación (izquierda, centro, derecha, justificado) y sangría de primera
línea; negrita, cursiva y subrayado; listas con viñetas y numeradas; saltos de línea.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser

from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido

ALINEACIONES = ("izquierda", "centro", "derecha", "justificado")
_ALINEACION_CSS = {
    "left": "izquierda",
    "start": "izquierda",
    "center": "centro",
    "right": "derecha",
    "end": "derecha",
    "justify": "justificado",
}
_CSS_ALINEACION = {"centro": "center", "derecha": "right", "justificado": "justify"}
MAX_HTML = 200_000  # caracteres del HTML recibido (el texto plano tiene su propio límite)
_MAX_BLOQUES = 2000


@dataclass(frozen=True, slots=True)
class Tramo:
    """Un pedazo de texto con el mismo formato. `\n` dentro del texto es un salto de línea."""

    texto: str
    negrita: bool = False
    cursiva: bool = False
    subrayado: bool = False


@dataclass(frozen=True, slots=True)
class Bloque:
    """Un párrafo o un ítem de lista. `lista` es None (párrafo), «viñetas» o «numerada»; en las
    numeradas, `numero` es la posición dentro de su lista (1, 2, 3…)."""

    tramos: tuple[Tramo, ...]
    alineacion: str = "izquierda"
    sangria: bool = False
    lista: str | None = None
    numero: int = 0

    @property
    def texto(self) -> str:
        return "".join(t.texto for t in self.tramos)


# --- Lectura del HTML del editor -----------------------------------------------------------------

_ESTILO_ALINEACION = re.compile(r"text-align\s*:\s*([a-z]+)", re.IGNORECASE)
_ESTILO_SANGRIA = re.compile(r"text-indent\s*:\s*[1-9]", re.IGNORECASE)
_ESPACIOS = re.compile(r"[ \t\r\n\f\v]+")
_NEGRITA = {"strong", "b"}
_CURSIVA = {"em", "i"}
_SUBRAYADO = {"u", "ins"}
_BLOQUES = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}
_DESCARTAR_CONTENIDO = {"script", "style", "template", "iframe", "object", "noscript", "head"}


@dataclass(slots=True)
class _BloqueEnCurso:
    alineacion: str
    sangria: bool
    lista: str | None
    numero: int
    tramos: list[Tramo] = field(default_factory=list)


class _Lector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.bloques: list[Bloque] = []
        self._actual: _BloqueEnCurso | None = None
        self._formato = {"negrita": 0, "cursiva": 0, "subrayado": 0}
        self._listas: list[list[str | int]] = []  # [tipo, contador]
        self._descartando = 0

    # Bloques -------------------------------------------------------------------------------
    def _cerrar(self) -> None:
        if self._actual is None:
            return
        tramos = _unir_tramos(self._actual.tramos)
        if tramos or self._actual.lista:
            if len(self.bloques) >= _MAX_BLOQUES:
                raise ExpedienteInvalido("El texto es demasiado largo.")
            self.bloques.append(
                Bloque(
                    tramos=tramos,
                    alineacion=self._actual.alineacion,
                    sangria=self._actual.sangria,
                    lista=self._actual.lista,
                    numero=self._actual.numero,
                )
            )
        self._actual = None

    def _abrir(self, attrs: list[tuple[str, str | None]], item: bool) -> None:
        self._cerrar()
        estilo = " ".join(v or "" for k, v in attrs if k == "style")
        alineacion = "izquierda"
        if m := _ESTILO_ALINEACION.search(estilo):
            alineacion = _ALINEACION_CSS.get(m.group(1).lower(), "izquierda")
        for k, v in attrs:
            if k == "align" and v:
                alineacion = _ALINEACION_CSS.get(v.lower(), alineacion)
        sangria = bool(_ESTILO_SANGRIA.search(estilo)) or any(
            k == "data-sangria" and v not in (None, "", "0", "false") for k, v in attrs
        )
        lista: str | None = None
        numero = 0
        if item and self._listas:
            datos = self._listas[-1]
            lista = str(datos[0])
            datos[1] = int(datos[1]) + 1
            numero = int(datos[1])
        self._actual = _BloqueEnCurso(alineacion, sangria and lista is None, lista, numero)

    def _agregar(self, texto: str) -> None:
        if self._actual is None:
            self._actual = _BloqueEnCurso("izquierda", False, None, 0)
        self._actual.tramos.append(
            Tramo(
                texto,
                self._formato["negrita"] > 0,
                self._formato["cursiva"] > 0,
                self._formato["subrayado"] > 0,
            )
        )

    # HTMLParser ----------------------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DESCARTAR_CONTENIDO:
            self._descartando += 1
            return
        if self._descartando:
            return
        if tag in ("ul", "ol"):
            self._cerrar()
            self._listas.append(["numerada" if tag == "ol" else "viñetas", 0])
        elif tag == "li":
            self._abrir(attrs, item=True)
        elif tag in _BLOQUES:
            # Un párrafo dentro de un ítem de lista sigue siendo el mismo ítem.
            if self._actual is not None and self._actual.lista and not self._actual.tramos:
                return
            if self._actual is not None and self._actual.lista:
                self._agregar("\n")
                return
            self._abrir(attrs, item=False)
        elif tag == "br":
            self._agregar("\n")
        elif tag in _NEGRITA:
            self._formato["negrita"] += 1
        elif tag in _CURSIVA:
            self._formato["cursiva"] += 1
        elif tag in _SUBRAYADO:
            self._formato["subrayado"] += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br" and not self._descartando:
            self._agregar("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DESCARTAR_CONTENIDO:
            self._descartando = max(0, self._descartando - 1)
            return
        if self._descartando:
            return
        if tag in ("ul", "ol"):
            self._cerrar()
            if self._listas:
                self._listas.pop()
        elif tag == "li":
            self._cerrar()
        elif tag in _BLOQUES:
            if self._actual is not None and not self._actual.lista:
                self._cerrar()
        elif tag in _NEGRITA:
            self._formato["negrita"] = max(0, self._formato["negrita"] - 1)
        elif tag in _CURSIVA:
            self._formato["cursiva"] = max(0, self._formato["cursiva"] - 1)
        elif tag in _SUBRAYADO:
            self._formato["subrayado"] = max(0, self._formato["subrayado"] - 1)

    def handle_data(self, data: str) -> None:
        if self._descartando:
            return
        limpio = _ESPACIOS.sub(" ", data.replace(" ", " "))
        if not limpio.strip() and self._actual is None:
            return  # espacios entre etiquetas de bloque
        self._agregar(limpio)

    def close(self) -> None:
        super().close()
        self._cerrar()


def _unir_tramos(tramos: list[Tramo]) -> tuple[Tramo, ...]:
    """Une tramos seguidos con el mismo formato y quita espacios al principio y al final."""
    unidos: list[Tramo] = []
    for t in tramos:
        if not t.texto:
            continue
        if unidos and (unidos[-1].negrita, unidos[-1].cursiva, unidos[-1].subrayado) == (
            t.negrita,
            t.cursiva,
            t.subrayado,
        ):
            unidos[-1] = replace(unidos[-1], texto=unidos[-1].texto + t.texto)
        else:
            unidos.append(t)
    # Espacios dobles (también entre dos tramos), junto a los saltos de línea y en los extremos.
    salida: list[Tramo] = []
    for t in unidos:
        texto = re.sub(r" *\n *", "\n", re.sub(r" {2,}", " ", t.texto))
        if salida and salida[-1].texto.endswith((" ", "\n")) and texto.startswith(" "):
            texto = texto.lstrip(" ")
        salida.append(replace(t, texto=texto))
    if salida:
        salida[0] = replace(salida[0], texto=salida[0].texto.lstrip(" \n"))
        salida[-1] = replace(salida[-1], texto=salida[-1].texto.rstrip(" \n"))
    return tuple(t for t in salida if t.texto)


def leer_html(contenido: str) -> tuple[Bloque, ...]:
    if len(contenido) > MAX_HTML:
        raise ExpedienteInvalido("El texto es demasiado largo.")
    lector = _Lector()
    lector.feed(contenido)
    lector.close()
    return tuple(lector.bloques)


def desde_texto(texto: str) -> tuple[Bloque, ...]:
    """Texto plano: un párrafo por cada línea en blanco; los demás saltos, tal cual."""
    normal = texto.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normal:
        return ()
    return tuple(
        Bloque(tramos=(Tramo(p.strip("\n")),)) for p in re.split(r"\n\s*\n", normal) if p.strip()
    )


# --- Salidas -----------------------------------------------------------------------------------


def tiene_formato(bloques: tuple[Bloque, ...]) -> bool:
    """Si hay algo que el texto plano no conserva (negrita, alineación, sangría, listas)."""
    return any(
        b.alineacion != "izquierda"
        or b.sangria
        or b.lista
        or any(t.negrita or t.cursiva or t.subrayado for t in b.tramos)
        for b in bloques
    )


def a_texto(bloques: tuple[Bloque, ...]) -> str:
    """Texto plano: párrafos separados por una línea en blanco; los ítems de una lista, seguidos."""
    partes: list[str] = []
    anterior: Bloque | None = None
    for b in bloques:
        prefijo = "• " if b.lista == "viñetas" else f"{b.numero}. " if b.lista else ""
        linea = prefijo + b.texto
        if anterior is not None:
            partes.append("\n" if (b.lista and anterior.lista == b.lista) else "\n\n")
        partes.append(linea)
        anterior = b
    return "".join(partes).strip()


def _tramo_html(t: Tramo) -> str:
    texto = html.escape(t.texto, quote=False).replace("\n", "<br>")
    if t.subrayado:
        texto = f"<u>{texto}</u>"
    if t.cursiva:
        texto = f"<em>{texto}</em>"
    if t.negrita:
        texto = f"<strong>{texto}</strong>"
    return texto


def _atributos(b: Bloque) -> str:
    estilos = []
    if b.alineacion != "izquierda":
        estilos.append(f"text-align: {_CSS_ALINEACION[b.alineacion]}")
    if b.sangria:
        estilos.append("text-indent: 2.5em")
    attrs = f' style="{"; ".join(estilos)}"' if estilos else ""
    if b.sangria:
        attrs += ' data-sangria="1"'
    return attrs


def a_html(bloques: tuple[Bloque, ...]) -> str:
    """HTML armado acá (nunca el recibido): es el que se guarda y el que vuelve al editor."""
    partes: list[str] = []
    lista_abierta: str | None = None
    for b in bloques:
        if lista_abierta and b.lista != lista_abierta:
            partes.append("</ol>" if lista_abierta == "numerada" else "</ul>")
            lista_abierta = None
        cuerpo = "".join(_tramo_html(t) for t in b.tramos)
        if b.lista:
            if lista_abierta != b.lista:
                partes.append("<ol>" if b.lista == "numerada" else "<ul>")
                lista_abierta = b.lista
            partes.append(f"<li{_atributos(b)}><p>{cuerpo}</p></li>")
        else:
            partes.append(f"<p{_atributos(b)}>{cuerpo}</p>")
    if lista_abierta:
        partes.append("</ol>" if lista_abierta == "numerada" else "</ul>")
    return "".join(partes)


def para_guardar(contenido_html: str) -> tuple[str, str | None]:
    """(texto plano, HTML con formato o None si no tiene) a partir de lo que mandó el editor."""
    bloques = leer_html(contenido_html)
    return a_texto(bloques), (a_html(bloques) if tiene_formato(bloques) else None)


def bloques_de(texto: str, formato: str | None) -> tuple[Bloque, ...]:
    """Bloques de una actuación guardada: del HTML si tiene formato; si no, del texto plano."""
    return leer_html(formato) if formato else desde_texto(texto)
