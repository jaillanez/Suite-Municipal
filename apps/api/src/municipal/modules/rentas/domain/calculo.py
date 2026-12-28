"""Cálculo de lo que corresponde pagar según la OTA (calculadora de Rentas).

Los valores llegan de afuera, ya elegidos para la fecha: acá no hay ningún importe fijo. Dos
puntos de la OTA 2027 admiten más de una lectura: son un criterio que se elige en Configuración:

- el redondeo del artículo 3 (a la UTM por su valor o al total ya bonificado);
- en un baldío, si se reduce el descuento total o cada bonificación (art. 7).

El municipio definió el 2026-12-28 que las bonificaciones van una sobre el resultado de la otra,
que se redondea al final y que en un baldío cada una va a la mitad. También, que no se corta en el
40 % que el artículo 7 pone de tope: queda como opción de Configuración, desactivada.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP, Decimal
from enum import StrEnum

from municipal.modules.rentas.domain.catalogo import (
    METROS_EXENTOS,
    ModoCantidad,
    Multiplicador,
    RentasInvalida,
    TipoValor,
    ValorCargado,
    leer_numero,
)
from municipal.shared.domain.dinero import formatear_pesos, importe

CIEN = Decimal(100)
SIN_REDONDEO = (
    "Se calcula con un porcentaje: no se redondea, porque el artículo 3 habla solo de lo que se "
    "calcula en UTM."
)


class Redondeo(StrEnum):
    AL_FINAL = "al_final"
    ANTES = "antes"


class OrdenBaldio(StrEnum):
    TOPE_PRIMERO = "tope_primero"
    MITAD_PRIMERO = "mitad_primero"


class FormaPago(StrEnum):
    MENSUAL = "mensual"
    SEMESTRAL = "semestral"
    ANUAL = "anual"


MESES = {FormaPago.MENSUAL: 1, FormaPago.SEMESTRAL: 6, FormaPago.ANUAL: 12}


@dataclass(frozen=True, slots=True)
class Criterios:
    redondeo: Redondeo = Redondeo.AL_FINAL
    baldio: OrdenBaldio = OrdenBaldio.MITAD_PRIMERO
    aplica_tope: bool = False


@dataclass(frozen=True, slots=True)
class Paso:
    detalle: str
    importe: Decimal | None = None
    articulo: str = ""


@dataclass(slots=True)
class Resultado:
    titulo: str
    total: Decimal
    pasos: list[Paso] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Bonificaciones:
    responsable: bool = False
    riva: bool = False
    electronico: bool = False


def numero(n: Decimal) -> str:
    """«1.550», «82,5»: sin ceros de más."""
    entero, _, dec = f"{n:,.4f}".partition(".")
    dec = dec.rstrip("0")
    return entero.replace(",", ".") + (f",{dec}" if dec else "")


class Tarifa:
    """Los valores vigentes en la fecha del cálculo."""

    def __init__(self, valores: Mapping[str, ValorCargado]) -> None:
        self._valores = valores

    def __getitem__(self, codigo: str) -> Decimal:
        return self.cargado(codigo).valor

    def cargado(self, codigo: str) -> ValorCargado:
        v = self._valores.get(codigo)
        if v is None:
            raise RentasInvalida(
                "Falta cargar un valor de la ordenanza para esa fecha. Revisalo en «Valores de la "
                "OTA»."
            )
        return v

    def art(self, codigo: str) -> str:
        return self.cargado(codigo).articulo

    def redondear(self, monto: Decimal) -> Decimal:
        """Hacia abajo al múltiplo (artículo 3), con un mínimo si hay algo para pagar."""
        if monto <= 0:
            return importe(0)
        multiplo = self["redondeo"]
        bajo = (monto / multiplo).to_integral_value(ROUND_DOWN) * multiplo
        return importe(max(bajo, self["minimo_liquidacion"]))


@dataclass(frozen=True, slots=True)
class Descuento:
    """Las bonificaciones que corresponden, para aplicarlas sobre un importe."""

    elegidas: tuple[tuple[str, str], ...]  # código y nombre
    baldio: bool
    orden: OrdenBaldio
    con_tope: bool

    def aplicar(self, t: Tarifa, pasos: list[Paso], monto: Decimal) -> Decimal:
        """Una sobre el resultado de la otra (decisión del municipio, 2026-12-28).

        El tope del artículo 7 va solo si está activado en Configuración. En un baldío van a la
        mitad: el descuento total (ya con el tope) o cada una (antes del tope).
        """
        if not self.elegidas:
            return monto
        mitad = (CIEN - t["bonif:baldio"]) / CIEN if self.baldio else Decimal(1)
        cada_una = mitad if self.orden is OrdenBaldio.MITAD_PRIMERO else Decimal(1)
        queda = monto
        for codigo, nombre in self.elegidas:
            pct = t[codigo] * cada_una
            baja = importe(queda * pct / CIEN)
            queda -= baja
            nota = f" (la mitad de {numero(t[codigo])} %, por ser baldío)" if cada_una != 1 else ""
            pasos.append(
                Paso(
                    f"Bonificación {nombre}: {numero(pct)} %{nota}, quedan "
                    + formatear_pesos(importe(queda)).replace(" ", "\u00a0"),
                    -baja,
                    t.art(codigo),
                )
            )
        tope = t["bonif:tope"]
        minimo = monto - importe(monto * tope / CIEN)
        if self.con_tope and queda < minimo:
            queda = minimo
            pasos.append(
                Paso(
                    f"El descuento no puede pasar del {numero(tope)} %: queda en",
                    importe(queda),
                    t.art("bonif:tope"),
                )
            )
        if mitad != cada_una:
            queda = monto - importe((monto - queda) * mitad)
            pasos.append(
                Paso(
                    f"Por ser baldío, el descuento se reduce un {numero(t['bonif:baldio'])} %: "
                    "queda en",
                    importe(queda),
                    t.art("bonif:baldio"),
                )
            )
        return queda


def _descuento(
    b: Bonificaciones | None, pago: FormaPago, criterios: Criterios, *, baldio: bool = False
) -> Descuento:
    b = b or Bonificaciones()
    posibles = (
        (b.responsable, "bonif:responsable", "Vecino Responsable"),
        (pago is FormaPago.ANUAL, "bonif:anual", "Pago anual anticipado"),
        (pago is FormaPago.SEMESTRAL, "bonif:semestral", "Pago semestral anticipado"),
        (b.riva, "bonif:riva", "Tarjeta RIVA+"),
        (b.electronico, "bonif:electronico", "Pago por la página web"),
    )
    return Descuento(
        tuple((codigo, nombre) for va, codigo, nombre in posibles if va),
        baldio,
        criterios.baldio,
        criterios.aplica_tope,
    )


def _cerrar(
    t: Tarifa,
    titulo: str,
    pasos: list[Paso],
    monto: Decimal,
    descuento: Descuento,
    criterios: Criterios,
    *,
    en_utm: bool = True,
) -> Resultado:
    """Bonificación y redondeo. El redondeo es de lo que se calcula en UTM (artículo 3)."""
    antes = en_utm and criterios.redondeo is Redondeo.ANTES
    if antes:
        monto = _paso_redondeo(t, pasos, monto)
    monto = descuento.aplicar(t, pasos, monto)
    if en_utm and not antes:
        monto = _paso_redondeo(t, pasos, monto)
    resultado = Resultado(titulo, importe(monto), pasos)
    if not en_utm:
        resultado.avisos.append(SIN_REDONDEO)
    return resultado


def _paso_redondeo(t: Tarifa, pasos: list[Paso], monto: Decimal) -> Decimal:
    redondo = t.redondear(monto)
    if redondo != importe(monto):
        pasos.append(
            Paso(
                f"Redondeo al múltiplo de {formatear_pesos(t['redondeo'])}",
                redondo,
                t.art("redondeo"),
            )
        )
    return redondo


def _utm_a_pesos(t: Tarifa, utm: Decimal, pasos: list[Paso]) -> Decimal:
    monto = utm * t["utm"]
    pasos.append(
        Paso(f"{numero(utm)} UTM × {formatear_pesos(t['utm'])}", importe(monto), t.art("utm"))
    )
    return monto


def _periodo(pago: FormaPago) -> str:
    return {
        FormaPago.MENSUAL: "por mes",
        FormaPago.SEMESTRAL: "un semestre (6 cuotas)",
        FormaPago.ANUAL: "todo el año (12 cuotas)",
    }[pago]


def _aviso_plazo(resultado: Resultado, pago: FormaPago) -> None:
    if pago is not FormaPago.MENSUAL:
        resultado.avisos.append(
            "La bonificación por pago anticipado tiene fecha límite: mirala en «Valores de la "
            "OTA», Bonificaciones."
        )


CATEGORIAS_INMUEBLE = ("A", "B", "C", "D", "E", "F")


def inmueble(
    t: Tarifa,
    criterios: Criterios,
    *,
    categoria: str,
    propiedad_horizontal: bool = False,
    baldio: bool = False,
    unidades_excedentes: int = 0,
    pago: FormaPago = FormaPago.MENSUAL,
    bonificaciones: Bonificaciones | None = None,
) -> Resultado:
    if categoria not in CATEGORIAS_INMUEBLE:
        raise RentasInvalida("Elegí la categoría del inmueble, de la A a la F.")
    titulo = f"Inmueble categoría {categoria}, {_periodo(pago)}"
    if categoria == "A":
        return Resultado(titulo, importe(0), [Paso("La categoría A está exenta", articulo="13")])
    if unidades_excedentes < 0 or unidades_excedentes > 1000:
        raise RentasInvalida("Las unidades excedentes van de 0 a 1.000.")
    if unidades_excedentes and propiedad_horizontal:
        raise RentasInvalida(
            "El adicional por unidades excedentes es para inmuebles sin subdividir: no va junto "
            "con propiedad horizontal."
        )
    if unidades_excedentes and baldio:
        raise RentasInvalida("Un baldío no tiene unidades excedentes.")
    cod = f"inmueble:{categoria}"
    meses = MESES[pago]
    utm = t[cod] * meses
    cuotas = f" × {meses} cuotas" if meses > 1 else ""
    pasos = [Paso(f"Tasa: {numero(t[cod])} UTM{cuotas}", articulo=t.art(cod))]
    if propiedad_horizontal:
        pct = t["inmueble:ph"]
        utm = utm * (CIEN - pct) / CIEN
        pasos.append(
            Paso(
                f"Propiedad horizontal: {numero(pct)} % menos, quedan {numero(utm)} UTM",
                articulo=t.art("inmueble:ph"),
            )
        )
    if unidades_excedentes:
        pct = t["inmueble:unidad_excedente"]
        utm = utm * (CIEN + pct * unidades_excedentes) / CIEN
        pasos.append(
            Paso(
                f"Unidades excedentes: {unidades_excedentes} × {numero(pct)} % más, son "
                f"{numero(utm)} UTM",
                articulo=t.art("inmueble:unidad_excedente"),
            )
        )
    monto = _utm_a_pesos(t, utm, pasos)
    descuento = _descuento(bonificaciones, pago, criterios, baldio=baldio)
    r = _cerrar(t, titulo, pasos, monto, descuento, criterios)
    _aviso_plazo(r, pago)
    return r


class Regimen(StrEnum):
    MONOTRIBUTO = "monotributo"
    GENERAL = "general"
    SEGUROS = "seguros"
    BANCOS = "bancos"
    BEBIDAS = "bebidas"
    COMBUSTIBLES = "combustibles"
    EDUCATIVO = "educativo"
    AGROPECUARIA = "agropecuaria"
    FRUTAS = "frutas"
    MINAS = "minas"


ETIQUETA_REGIMEN: dict[Regimen, str] = {
    Regimen.MONOTRIBUTO: "Monotributo",
    Regimen.GENERAL: "Régimen General (Responsable Inscripto)",
    Regimen.SEGUROS: "Seguros, riesgos del trabajo y cobranzas no bancarias",
    Regimen.BANCOS: "Bancos y entidades financieras",
    Regimen.BEBIDAS: "Distribución mayorista exclusiva de bebidas o cigarrillos",
    Regimen.COMBUSTIBLES: "Venta minorista de combustibles y GNC",
    Regimen.EDUCATIVO: "Establecimiento educativo privado con fines de lucro",
    Regimen.AGROPECUARIA: "Industria agropecuaria",
    Regimen.FRUTAS: "Procesadora de frutas, hortalizas o legumbres",
    Regimen.MINAS: "Minas, canteras e industria manufacturera",
}
CATEGORIAS_MONOTRIBUTO = tuple("ABCDEFGHIJK")
ZONAS = ("A", "B")
SIN_ZONA = frozenset(
    {
        Regimen.MONOTRIBUTO,
        Regimen.EDUCATIVO,
        Regimen.AGROPECUARIA,
        Regimen.FRUTAS,
        Regimen.MINAS,
    }
)
_POR_INGRESOS = {
    Regimen.AGROPECUARIA: "comercio:agropecuaria",
    Regimen.FRUTAS: "comercio:frutas",
    Regimen.MINAS: "comercio:minas",
}


def categoria_general(t: Tarifa, facturacion: Decimal) -> str | None:
    """Categoría I a III según la facturación mensual; None si es Gran Contribuyente."""
    for cat in ("I", "II", "III"):
        if facturacion <= t[f"comercio:tramo:{cat}"]:
            return cat
    return None


def comercio(
    t: Tarifa,
    criterios: Criterios,
    *,
    regimen: Regimen,
    categoria: str = "",
    zona: str = "",
    facturacion: Decimal | None = None,
    alumnos: int | None = None,
    alta_nueva: bool = False,
    pago: FormaPago = FormaPago.MENSUAL,
    bonificaciones: Bonificaciones | None = None,
) -> Resultado:
    titulo = f"{ETIQUETA_REGIMEN[regimen]}, {_periodo(pago)}"
    meses = MESES[pago]
    if regimen not in SIN_ZONA and zona not in ZONAS:
        raise RentasInvalida("Elegí la zona del comercio: A o B.")

    def ingresos(que: str) -> Decimal:
        if facturacion is None or facturacion <= 0:
            raise RentasInvalida(f"Escribí {que}.")
        return facturacion

    def fijo(codigo: str, encuadre: str, avisos: Sequence[str] = ()) -> Resultado:
        utm = t[codigo] * meses
        cuotas = f" × {meses} cuotas" if meses > 1 else ""
        pasos = [Paso(f"{encuadre}: {numero(t[codigo])} UTM{cuotas}", articulo=t.art(codigo))]
        monto = _utm_a_pesos(t, utm, pasos)
        r = _bonificar(pasos, monto, en_utm=True)
        r.avisos[:0] = avisos
        return r

    def _bonificar(pasos: list[Paso], monto: Decimal, *, en_utm: bool) -> Resultado:
        descuento = _descuento(bonificaciones, pago, criterios)
        r = _cerrar(t, titulo, pasos, monto, descuento, criterios, en_utm=en_utm)
        _aviso_plazo(r, pago)
        return r

    def solo_mensual() -> None:
        if pago is not FormaPago.MENSUAL:
            raise RentasInvalida(
                "Lo que se calcula sobre los ingresos de cada mes no se puede calcular por "
                "adelantado: elegí el pago mensual."
            )

    if regimen is Regimen.MONOTRIBUTO:
        if categoria not in CATEGORIAS_MONOTRIBUTO:
            raise RentasInvalida("Elegí la categoría de monotributo, de la A a la K.")
        cod = f"comercio:mono:{categoria}"
        if alta_nueva:
            exentos = t["comercio:mono:meses_exentos"]
            if pago is not FormaPago.MENSUAL:
                raise RentasInvalida("Para un alta nueva elegí el pago mensual.")
            return Resultado(
                titulo,
                importe(0),
                [
                    Paso(
                        f"Alta nueva: exenta los primeros {numero(exentos)} meses desde la "
                        "inscripción municipal",
                        articulo=t.art("comercio:mono:meses_exentos"),
                    )
                ],
                [f"Después de esos meses paga {numero(t[cod])} UTM por mes."],
            )
        return fijo(cod, f"Categoría {categoria} de ARCA")

    if regimen is Regimen.EDUCATIVO:
        if alumnos is None or alumnos < 1:
            raise RentasInvalida("Escribí la cantidad de alumnos.")
        limite = t["comercio:educativo:limite"]
        if alumnos <= limite:
            return fijo("comercio:educativo:hasta", f"Hasta {numero(limite)} alumnos")
        return fijo("comercio:educativo:mas", f"Más de {numero(limite)} alumnos")

    if regimen in _POR_INGRESOS:
        solo_mensual()
        cod = _POR_INGRESOS[regimen]
        base = ingresos("los ingresos brutos del mes")
        monto = importe(base * t[cod] / CIEN)
        pasos = [
            Paso(f"{numero(t[cod])} % de {formatear_pesos(base)}", monto, t.art(cod)),
        ]
        return _bonificar(pasos, monto, en_utm=False)

    limite_grande = t["comercio:tramo:III"]
    aviso_grande = (
        f"Si factura más de {formatear_pesos(limite_grande)} por mes, la ordenanza no aclara si "
        "sigue en esta categoría o pasa a Gran Contribuyente: consultalo con Comercio."
    )
    if regimen is Regimen.SEGUROS:
        return fijo(f"comercio:general:IV:{zona}", f"Categoría IV, Zona {zona}", [aviso_grande])
    if regimen is Regimen.BANCOS:
        return fijo(f"comercio:general:V:{zona}", f"Categoría V, Zona {zona}", [aviso_grande])

    base = ingresos(
        "el margen (venta menos compra) del mes"
        if regimen is Regimen.COMBUSTIBLES
        else "la facturación mensual"
    )
    cat = categoria_general(t, base)
    if cat is not None:
        que = "margen" if regimen is Regimen.COMBUSTIBLES else "facturación"
        return fijo(
            f"comercio:general:{cat}:{zona}",
            f"Categoría {cat} por su {que}, Zona {zona}",
        )
    if regimen is Regimen.BEBIDAS:
        return fijo(
            f"comercio:general:III:{zona}",
            f"Categoría III, Zona {zona} (régimen especial, art. 21 d)",
        )
    if regimen is Regimen.COMBUSTIBLES:
        raise RentasInvalida(
            "El margen supera el último tramo de la escala y la ordenanza no dice qué corresponde. "
            "Consultalo con Comercio."
        )
    solo_mensual()
    pct = t["comercio:grande:alicuota"]
    por_ingresos = importe(base * pct / CIEN)
    minimo_utm = t["comercio:grande:minimo"]
    minimo = importe(minimo_utm * t["utm"])
    articulo = t.art("comercio:grande:alicuota")
    pasos = [
        Paso(
            f"Gran Contribuyente: {numero(pct)} % de {formatear_pesos(base)}",
            por_ingresos,
            articulo,
        )
    ]
    if por_ingresos < minimo:
        pasos.append(Paso(f"Corresponde el mínimo de {numero(minimo_utm)} UTM", minimo, articulo))
        r = _bonificar(pasos, minimo, en_utm=True)
    else:
        r = _bonificar(pasos, por_ingresos, en_utm=False)
    r.avisos.append("El pago mensual es a cuenta de la determinación definitiva.")
    return r


@dataclass(frozen=True, slots=True)
class Vivienda:
    """Lo que hace falta saber de una obra privada para descontar los metros exentos."""

    unica: bool  # la primera y única vivienda familiar de un particular
    construidos: str = ""  # m² que ya tiene, si es una ampliación


def _descontar_exentos(
    t: Tarifa, codigo: str, metros: Decimal, vivienda: Vivienda, pasos: list[Paso]
) -> Decimal:
    """Los m² que pagan. Lo ya construido consume los exentos (artículo 42)."""
    exentos = t[codigo]
    construidos = Decimal(0)
    if vivienda.construidos.strip():
        construidos = leer_numero(vivienda.construidos, "Metros ya construidos")
    quedan = max(exentos - construidos, Decimal(0))
    if construidos:
        pasos.append(
            Paso(
                f"Ya tiene {numero(construidos)} m² construidos: de los {numero(exentos)} m² "
                f"exentos quedan {numero(quedan)}",
                articulo=t.art(codigo),
            )
        )
    pagan = max(metros - quedan, Decimal(0))
    pasos.append(
        Paso(
            f"Primera y única vivienda: {numero(metros)} m² menos {numero(quedan)} m² exentos, "
            f"pagan {numero(pagan)} m²",
            articulo=t.art(codigo),
        )
    )
    return pagan


def arancel(
    t: Tarifa,
    codigo: str,
    nombre: str,
    tipo: TipoValor,
    multiplicadores: Sequence[Multiplicador],
    cantidades: Sequence[str],
    vivienda: Vivienda | None = None,
) -> Resultado:
    exentos = METROS_EXENTOS.get(codigo)
    if exentos and vivienda is None:
        raise RentasInvalida("Indicá si es la primera y única vivienda familiar.")
    if len(cantidades) != len(multiplicadores):
        raise RentasInvalida("Completá todas las cantidades.")
    leidas: list[tuple[Multiplicador, Decimal]] = []
    for m, texto in zip(multiplicadores, cantidades, strict=True):
        if not texto.strip():
            raise RentasInvalida(f"Completá «{m.nombre}».")
        n = leer_numero(texto, m.nombre, 0 if m.modo is ModoCantidad.ENTERA else 2)
        if n <= 0:
            raise RentasInvalida(f"{m.nombre}: tiene que ser mayor que cero.")
        leidas.append((m, n))
    pasos: list[Paso] = []
    avisos: list[str] = []
    valor = t[codigo]
    producto = Decimal(1)
    partes: list[str] = []
    for m, n in leidas:
        usado = n
        if exentos and vivienda and vivienda.unica and m.modo is ModoCantidad.EXACTA:
            usado = _descontar_exentos(t, exentos, n, vivienda, pasos)
            if usado == 0:
                return Resultado(nombre, importe(0), pasos)
        elif m.modo is ModoCantidad.FRACCION:
            usado = n.to_integral_value(ROUND_CEILING)
            if usado != n:
                avisos.append(
                    f"{m.nombre}: {numero(n)} se cuenta como {numero(usado)} porque se cobra por "
                    "unidad o fracción."
                )
        producto *= usado
        partes.append(
            formatear_pesos(usado)
            if m.modo is ModoCantidad.PESOS
            else f"{numero(usado)} ({m.nombre.lower()})"
        )
    por = "".join(f" × {p}" for p in partes)
    if tipo is TipoValor.UTM:
        utm = valor * producto
        pasos.append(Paso(f"{numero(valor)} UTM{por}", articulo=t.art(codigo)))
        monto = _utm_a_pesos(t, utm, pasos)
        total = _paso_redondeo(t, pasos, monto)
        return Resultado(nombre, total, pasos, avisos)
    if tipo is TipoValor.PORCENTAJE:
        monto = (producto * valor / CIEN).quantize(Decimal("0.01"), ROUND_HALF_UP)
        pasos.append(Paso(f"{numero(valor)} %{por}", importe(monto), t.art(codigo)))
        avisos.append(SIN_REDONDEO)
        return Resultado(nombre, importe(monto), pasos, avisos)
    raise RentasInvalida("Ese valor no se liquida con la calculadora.")
