"""Datos que carga Rentas: contribuyentes, inmuebles, comercios y sus archivos.

Reglas de lo obligatorio y de cada formato. No importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from municipal.modules.rentas.domain.calculo import (
    CATEGORIAS_INMUEBLE,
    CATEGORIAS_MONOTRIBUTO,
    ETIQUETA_REGIMEN,
    SIN_ZONA,
    ZONAS,
    Regimen,
)
from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.contribuyente import clave, es_empresa
from municipal.modules.rentas.domain.liquidacion import Objeto, validar_documento, validar_objeto
from municipal.shared.domain.dinero import importe


class TipoInmueble(StrEnum):
    EDIFICADO = "edificado"
    BALDIO = "baldio"  # las bonificaciones van a la mitad (art. 7)


class CondicionIva(StrEnum):
    """Las del registro de proveedores, más quien no está inscripto (OTA, art. 19)."""

    RESPONSABLE_INSCRIPTO = "responsable_inscripto"
    MONOTRIBUTO = "monotributo"
    EXENTO = "exento"
    NO_ALCANZADO = "no_alcanzado"
    SIN_INSCRIPCION = "sin_inscripcion"


ETIQUETAS_IVA: dict[str, str] = {
    CondicionIva.RESPONSABLE_INSCRIPTO: "Responsable Inscripto",
    CondicionIva.MONOTRIBUTO: "Monotributo",
    CondicionIva.EXENTO: "Exento",
    CondicionIva.NO_ALCANZADO: "No alcanzado",
    CondicionIva.SIN_INSCRIPCION: "Sin inscripción en ARCA",
}


class Naturaleza(StrEnum):
    """La naturaleza jurídica (art. 24). La lista es una propuesta: la OTA no la enumera."""

    SA = "sa"
    SRL = "srl"
    SAS = "sas"
    SIMPLE = "simple"
    COOPERATIVA = "cooperativa"
    MUTUAL = "mutual"
    ASOCIACION = "asociacion"
    FUNDACION = "fundacion"
    SINDICATO = "sindicato"
    CONSORCIO = "consorcio"
    UNION_VECINAL = "union_vecinal"
    RELIGIOSA = "religiosa"
    ORGANISMO = "organismo"
    OTRA = "otra"


ETIQUETAS_NATURALEZA: dict[str, str] = {
    Naturaleza.SA: "Sociedad anónima (SA)",
    Naturaleza.SRL: "Sociedad de responsabilidad limitada (SRL)",
    Naturaleza.SAS: "Sociedad por acciones simplificada (SAS)",
    Naturaleza.SIMPLE: "Sociedad simple o de hecho",
    Naturaleza.COOPERATIVA: "Cooperativa",
    Naturaleza.MUTUAL: "Mutual",
    Naturaleza.ASOCIACION: "Asociación civil o club",
    Naturaleza.FUNDACION: "Fundación",
    Naturaleza.SINDICATO: "Sindicato",
    Naturaleza.CONSORCIO: "Consorcio de propietarios",
    Naturaleza.UNION_VECINAL: "Unión vecinal",
    Naturaleza.RELIGIOSA: "Institución religiosa",
    Naturaleza.ORGANISMO: "Organismo público",
    Naturaleza.OTRA: "Otra",
}


class Distrito(StrEnum):
    """Los dos que nombra la OTA para la categoría (art. 12)."""

    MARQUESADO = "marquesado"
    LA_BEBIDA = "la_bebida"
    OTRO = "otro"


class Subdivision(StrEnum):
    """Un inmueble mayor que todavía no tiene una nomenclatura por unidad (art. 14 a)."""

    DE_HECHO = "de_hecho"
    MENSURA = "mensura"


class Modalidad(StrEnum):
    LOCAL = "local"
    AMBULANTE = "ambulante"  # art. 26 c 1
    AMBULANTE_MOTOR = "ambulante_motor"  # art. 26 c 2
    KIOSCO = "kiosco"  # concesión en el espacio público, art. 28
    DIARIOS = "diarios"  # exento, art. 22


class Tenencia(StrEnum):
    """Con qué ocupa el local: lo pide Habilitaciones."""

    PROPIO = "propio"
    ALQUILADO = "alquilado"
    COMODATO = "comodato"


class TipoAnuncio(StrEnum):
    """Los que paga la publicidad (art. 32)."""

    AVISOS = "avisos"
    TOTEM = "totem"
    RUTAS = "rutas"
    LED = "led"
    EDIFICIO = "edificio"
    OTRA = "otra"


ETIQUETAS_ANUNCIO: dict[str, str] = {
    TipoAnuncio.AVISOS: "Aviso, marquesina, toldo o letrero con sponsor",
    TipoAnuncio.TOTEM: "Tótem",
    TipoAnuncio.RUTAS: "Aviso en ruta, terminal o baldío",
    TipoAnuncio.LED: "Pantalla LED",
    TipoAnuncio.EDIFICIO: "Cartel sobre edificio o cerramiento",
    TipoAnuncio.OTRA: "Otra publicidad",
}

ETIQUETAS: dict[str, dict[str, str]] = {
    "tipo": {"edificado": "Edificado", "baldio": "Baldío"},
    "condicion_iva": ETIQUETAS_IVA,
    "naturaleza": ETIQUETAS_NATURALEZA,
    "distrito": {"marquesado": "Marquesado", "la_bebida": "La Bebida", "otro": "Otro"},
    "subdivision": {"de_hecho": "Subdividido de hecho", "mensura": "Con mensura en trámite"},
    "modalidad": {
        "local": "Local",
        "ambulante": "Venta ambulante sin vehículo motorizado",
        "ambulante_motor": "Venta ambulante con vehículo motorizado",
        "kiosco": "Kiosco o proveeduría en concesión",
        "diarios": "Puesto de diarios y revistas",
    },
    "regimen": {r.value: e for r, e in ETIQUETA_REGIMEN.items()},
    "tenencia": {"propio": "Propio", "alquilado": "Alquilado", "comodato": "En comodato"},
}
# «Según su condición ante ARCA» es no elegir ninguno.
REGIMENES_ESPECIALES = frozenset(Regimen) - {Regimen.MONOTRIBUTO, Regimen.GENERAL}
CON_INGRESOS = frozenset(Regimen) - {
    Regimen.MONOTRIBUTO,
    Regimen.EDUCATIVO,
    Regimen.SEGUROS,
    Regimen.BANCOS,
}
MAXIMO_ANUNCIOS = 30


@dataclass(frozen=True, slots=True)
class Domicilio:
    calle: str = ""
    numero: str = ""
    cardinal: str = ""  # N, S, E u O, como en el callejero de Habilitaciones
    piso: str = ""
    depto: str = ""
    barrio: str = ""
    manzana: str = ""
    casa: str = ""
    localidad: str = ""
    provincia: str = ""
    codigo_postal: str = ""

    @property
    def vacio(self) -> bool:
        return not any(asdict(self).values())

    @property
    def completo(self) -> bool:
        """Se puede llegar: calle y número, o barrio, manzana y casa."""
        return bool((self.calle and self.numero) or (self.barrio and self.casa))

    def linea(self) -> str:
        cardinal = {"N": "Norte", "S": "Sur", "E": "Este", "O": "Oeste"}.get(self.cardinal, "")
        cp = f"CP {self.codigo_postal}" if self.codigo_postal else ""
        partes = (
            " ".join(t for t in (self.calle, self.numero, cardinal) if t),
            self.piso and f"piso {self.piso}",
            self.depto and f"depto. o local {self.depto}",
            self.barrio and f"barrio {self.barrio}",
            self.manzana and f"manzana {self.manzana}",
            self.casa and f"casa {self.casa}",
            self.localidad,
            self.provincia,
            cp,
        )
        return ", ".join(p for p in partes if p)


@dataclass(frozen=True, slots=True)
class Anuncio:
    tipo: str
    m2: Decimal
    cantidad: int = 1  # faces o carteles

    def linea(self) -> str:
        m2 = f"{self.m2:f}".rstrip("0").rstrip(".").replace(".", ",")
        return f"{ETIQUETAS_ANUNCIO[self.tipo]}: {self.cantidad} de {m2} m²"


@dataclass(frozen=True, slots=True)
class DatosContribuyente:
    documento: str
    apellido: str = ""
    nombres: str = ""
    razon_social: str = ""
    naturaleza: str = ""
    condicion_iva: str = ""
    categoria_monotributo: str = ""
    ingresos_brutos: str = ""
    riva: bool = False
    real: Domicilio = Domicilio()
    fiscal: Domicilio | None = None  # None: el mismo que el real
    avisos: Domicilio | None = None
    celular: str = ""
    telefono: str = ""
    correo: str = ""
    representante: str = ""
    representante_documento: str = ""
    representante_cargo: str = ""
    representante_celular: str = ""
    representante_correo: str = ""
    observaciones: str = ""


@dataclass(frozen=True, slots=True)
class DatosInmueble:
    nomenclatura: str
    partes: Domicilio = Domicilio()
    distrito: str = ""
    tipo: str = ""
    categoria: str = ""
    propiedad_horizontal: bool = False
    unidades_excedentes: int = 0
    subdivision: str = ""
    unidades_resultantes: int | None = None
    consorcio: str = ""
    cloaca: bool | None = None
    superficie: Decimal | None = None
    superficie_cubierta: Decimal | None = None
    vivienda_unica: bool = False
    latitud: Decimal | None = None
    longitud: Decimal | None = None
    observaciones: str = ""


@dataclass(frozen=True, slots=True)
class DatosComercio:
    nombre: str
    rubro: str = ""
    partes: Domicilio = Domicilio()
    nomenclatura: str = ""
    numero: str | None = None
    modalidad: str = Modalidad.LOCAL
    regimen: str = ""  # especial, por la actividad; vacío: según la condición ante ARCA
    zona: str = ""
    inicio_el: date | None = None
    inscripto_el: date | None = None
    superficie: Decimal | None = None
    tenencia: str = ""
    galeria: str = ""
    ingresos: Decimal | None = None
    ingresos_mes: date | None = None  # el mes que declaró
    declarado_el: date | None = None
    estacional: bool = False
    alumnos: int | None = None
    libreta_vence_el: date | None = None
    manipulacion_vence_el: date | None = None
    concesion_hasta: date | None = None
    mesas_m2: Decimal | None = None
    boxes: int = 0
    anuncios: tuple[Anuncio, ...] = ()
    celular: str = ""
    correo: str = ""
    latitud: Decimal | None = None
    longitud: Decimal | None = None
    observaciones: str = ""


def _texto(valor: str, maximo: int, que: str) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) > maximo:
        raise RentasInvalida(f"{que}: hasta {maximo} letras.")
    return limpio


def _obligatorio(valor: str, maximo: int, que: str) -> str:
    limpio = _texto(valor, maximo, que)
    if len(limpio) < 2:
        raise RentasInvalida(f"Falta completar: {que.lower()}.")
    return limpio


def _telefono(valor: str, que: str) -> str:
    limpio = _texto(valor, 40, que)
    if limpio and not 10 <= len(re.sub(r"\D", "", limpio)) <= 15:
        raise RentasInvalida(f"{que}: escribilo con la característica, por ejemplo 264 4000000.")
    return limpio


def _correo(valor: str) -> str:
    limpio = valor.strip().lower()
    if limpio and (len(limpio) > 255 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", limpio)):
        raise RentasInvalida("El correo no está bien escrito.")
    return limpio


def _ubicacion(
    latitud: Decimal | None, longitud: Decimal | None
) -> tuple[Decimal | None, Decimal | None]:
    if latitud is None and longitud is None:
        return None, None
    if latitud is None or longitud is None:
        raise RentasInvalida("La ubicación lleva la latitud y la longitud.")
    # Provincia de San Juan, con margen: un punto afuera es un error de carga.
    if not (Decimal(-33) <= latitud <= Decimal(-28) and Decimal(-71) <= longitud <= Decimal(-66)):
        raise RentasInvalida("La ubicación quedó fuera de la provincia de San Juan.")
    seis = Decimal("0.000001")
    return latitud.quantize(seis), longitud.quantize(seis)


def _elegido(valor: str, opciones: Iterable[str], que: str) -> str:
    if valor and valor not in opciones:
        raise RentasInvalida(f"{que}: elegí una opción de la lista.")
    return str(valor)


def _metros(valor: Decimal | None, que: str) -> Decimal | None:
    if valor is None:
        return None
    if not 0 < valor < Decimal("1000000000"):
        raise RentasInvalida(f"{que}: tiene que ser mayor que cero.")
    return valor.quantize(Decimal("0.01"))


def _cantidad(valor: int, que: str) -> int:
    if not 0 <= valor <= 1000:
        raise RentasInvalida(f"{que}: va de 0 a 1.000.")
    return valor


def _domicilio(d: Domicilio, que: str) -> Domicilio:
    if d.cardinal not in ("", "N", "S", "E", "O"):
        raise RentasInvalida(f"{que}: elegí Norte, Sur, Este u Oeste.")
    limpio = Domicilio(
        **{
            campo: _texto(getattr(d, campo), maximo, f"{que}, {nombre}")
            for campo, maximo, nombre in (
                ("calle", 120, "calle"),
                ("numero", 20, "número"),
                ("cardinal", 1, "cardinal"),
                ("piso", 10, "piso"),
                ("depto", 20, "departamento o local"),
                ("barrio", 120, "barrio"),
                ("manzana", 20, "manzana"),
                ("casa", 20, "casa"),
                ("localidad", 100, "localidad"),
                ("provincia", 60, "provincia"),
                ("codigo_postal", 8, "código postal"),
            )
        }
    )
    if limpio.codigo_postal and not re.fullmatch(r"[A-Za-z0-9]{4,8}", limpio.codigo_postal):
        raise RentasInvalida(f"{que}: el código postal lleva entre 4 y 8 letras o números.")
    return limpio


def _otro_domicilio(d: Domicilio | None, que: str) -> Domicilio | None:
    if d is None:
        return None
    limpio = _domicilio(d, que)
    if limpio.vacio:
        raise RentasInvalida(f"{que}: completalo o marcá que es el mismo que el domicilio real.")
    return limpio


def _documento_exacto(valor: str) -> str:
    limpio = validar_documento(valor)
    if len(limpio) in (9, 10):
        raise RentasInvalida("El DNI lleva 7 u 8 números y el CUIT, 11.")
    if len(limpio) == 11 and not cuit_valido(limpio):
        raise RentasInvalida("El CUIT no es correcto: revisá los números.")
    return limpio


def validar_contribuyente(d: DatosContribuyente) -> DatosContribuyente:
    """Obligatorio: el documento y el nombre. Lo demás se puede completar después."""
    documento = _documento_exacto(d.documento)
    empresa = es_empresa(clave(documento))
    condicion = _elegido(d.condicion_iva, CondicionIva, "Condición ante el IVA")
    limpio = replace(
        d,
        documento=documento,
        condicion_iva=condicion,
        categoria_monotributo=_elegido(
            d.categoria_monotributo if condicion == CondicionIva.MONOTRIBUTO else "",
            CATEGORIAS_MONOTRIBUTO,
            "Categoría de monotributo",
        ),
        ingresos_brutos=_texto(d.ingresos_brutos, 30, "Ingresos Brutos"),
        real=_domicilio(d.real, "Domicilio real"),
        fiscal=_otro_domicilio(d.fiscal, "Domicilio fiscal"),
        avisos=_otro_domicilio(d.avisos, "Domicilio para avisos"),
        celular=_telefono(d.celular, "Celular"),
        telefono=_telefono(d.telefono, "Otro teléfono"),
        correo=_correo(d.correo),
        observaciones=_texto(d.observaciones, 1000, "Observaciones"),
    )
    if not empresa:
        return replace(
            limpio,
            apellido=_obligatorio(d.apellido, 100, "Apellido"),
            nombres=_obligatorio(d.nombres, 99, "Nombres"),
            razon_social="",
            naturaleza="",
            representante="",
            representante_documento="",
            representante_cargo="",
            representante_celular="",
            representante_correo="",
        )
    quien = d.representante_documento.strip()
    return replace(
        limpio,
        apellido="",
        nombres="",
        razon_social=_obligatorio(d.razon_social, 200, "Razón social"),
        naturaleza=_elegido(d.naturaleza, Naturaleza, "Naturaleza jurídica"),
        representante=_texto(d.representante, 200, "Representante"),
        representante_documento=_documento_exacto(quien) if quien else "",
        representante_cargo=_texto(d.representante_cargo, 80, "Cargo del representante"),
        representante_celular=_telefono(d.representante_celular, "Celular del representante"),
        representante_correo=_correo(d.representante_correo),
    )


def nombre_completo(d: DatosContribuyente) -> str:
    return d.razon_social or f"{d.apellido} {d.nombres}".strip()


def cuit_valido(cuit: str) -> bool:
    suma = sum(int(n) * f for n, f in zip(cuit, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2), strict=False))
    verificador = (11 - suma % 11) % 11
    return verificador != 10 and verificador == int(cuit[10])


def validar_inmueble(d: DatosInmueble) -> DatosInmueble:
    """Obligatorio: la nomenclatura. Lo demás se puede completar después."""
    if d.categoria and d.categoria not in CATEGORIAS_INMUEBLE:
        raise RentasInvalida("La categoría va de la A a la F.")
    excedentes = _cantidad(d.unidades_excedentes, "Unidades excedentes")
    if excedentes and d.propiedad_horizontal:
        raise RentasInvalida(
            "Las unidades excedentes son de un inmueble sin subdividir: no van junto con propiedad "
            "horizontal."
        )
    if excedentes and d.tipo == TipoInmueble.BALDIO:
        raise RentasInvalida("Un baldío no tiene unidades excedentes.")
    subdivision = _elegido(d.subdivision, Subdivision, "Subdivisión")
    resultantes = d.unidades_resultantes if subdivision else None
    if resultantes is not None and not 1 <= resultantes <= 10000:
        raise RentasInvalida("Unidades resultantes: va de 1 a 10.000.")
    latitud, longitud = _ubicacion(d.latitud, d.longitud)
    return replace(
        d,
        nomenclatura=validar_objeto(Objeto.INMUEBLE, d.nomenclatura),
        partes=_domicilio(d.partes, "Domicilio"),
        distrito=_elegido(d.distrito, Distrito, "Distrito"),
        tipo=_elegido(d.tipo, TipoInmueble, "Edificado o baldío"),
        subdivision=subdivision,
        unidades_resultantes=resultantes,
        consorcio=_texto(d.consorcio, 200, "Consorcio"),
        superficie=_metros(d.superficie, "Superficie del terreno"),
        superficie_cubierta=_metros(d.superficie_cubierta, "Superficie cubierta"),
        latitud=latitud,
        longitud=longitud,
        observaciones=_texto(d.observaciones, 1000, "Observaciones"),
    )


def _anuncio(a: Anuncio) -> Anuncio:
    m2 = _metros(a.m2, "Publicidad, metros cuadrados")
    if not a.tipo or m2 is None:
        raise RentasInvalida("Publicidad: elegí el tipo y escribí los metros cuadrados.")
    if not 1 <= a.cantidad <= 1000:
        raise RentasInvalida("Publicidad: la cantidad va de 1 a 1.000.")
    return Anuncio(_elegido(a.tipo, TipoAnuncio, "Publicidad"), m2, a.cantidad)


def validar_comercio(d: DatosComercio, hoy: date) -> DatosComercio:
    """Obligatorio: el nombre. Lo que no corresponde a la modalidad o al régimen no se guarda."""
    modalidad = _elegido(d.modalidad, Modalidad, "Modalidad") or Modalidad.LOCAL.value
    regimen = _elegido(d.regimen, REGIMENES_ESPECIALES, "Régimen especial")
    for fecha, que in (
        (d.inicio_el, "El inicio de actividades"),
        (d.inscripto_el, "La inscripción municipal"),
        (d.declarado_el, "La declaración jurada"),
        (d.ingresos_mes, "El mes declarado"),
    ):
        if fecha is not None and fecha > hoy:
            raise RentasInvalida(f"{que} no puede ser una fecha futura.")
    if d.ingresos is not None and not 0 <= d.ingresos < Decimal("1e16"):
        raise RentasInvalida("Los ingresos declarados no pueden ser negativos.")
    if d.alumnos is not None and not 0 < d.alumnos <= 100000:
        raise RentasInvalida("La matrícula tiene que ser mayor que cero.")
    if len(d.anuncios) > MAXIMO_ANUNCIOS:
        raise RentasInvalida(f"Publicidad: hasta {MAXIMO_ANUNCIOS} renglones.")
    latitud, longitud = _ubicacion(d.latitud, d.longitud)
    numero = (d.numero or "").strip()
    ambulante = modalidad in (Modalidad.AMBULANTE, Modalidad.AMBULANTE_MOTOR)
    return replace(
        d,
        nombre=_obligatorio(d.nombre, 200, "Nombre del comercio"),
        rubro=_texto(d.rubro, 120, "Rubro"),
        partes=_domicilio(d.partes, "Domicilio"),
        numero=validar_objeto(Objeto.COMERCIO, numero) if numero else None,
        nomenclatura=validar_objeto(Objeto.INMUEBLE, d.nomenclatura)
        if d.nomenclatura.strip()
        else "",
        modalidad=modalidad,
        regimen=regimen,
        zona=_elegido(d.zona, ZONAS, "Zona"),
        superficie=_metros(d.superficie, "Superficie del local"),
        tenencia=_elegido(d.tenencia, Tenencia, "Ocupación del local"),
        galeria=_texto(d.galeria, 200, "Galería o centro comercial"),
        ingresos=None if d.ingresos is None else importe(d.ingresos),
        ingresos_mes=None if d.ingresos_mes is None else d.ingresos_mes.replace(day=1),
        alumnos=d.alumnos if regimen == Regimen.EDUCATIVO else None,
        libreta_vence_el=d.libreta_vence_el if ambulante else None,
        manipulacion_vence_el=d.manipulacion_vence_el if ambulante else None,
        concesion_hasta=d.concesion_hasta if modalidad == Modalidad.KIOSCO else None,
        mesas_m2=_metros(d.mesas_m2, "Mesas y sillas"),
        boxes=_cantidad(d.boxes, "Estacionamientos reservados"),
        anuncios=tuple(_anuncio(a) for a in d.anuncios),
        celular=_telefono(d.celular, "Celular"),
        correo=_correo(d.correo),
        latitud=latitud,
        longitud=longitud,
        observaciones=_texto(d.observaciones, 1000, "Observaciones"),
    )


# --- Cómo paga y qué falta ---------------------------------------------------------------------


def regimen_de(especial: str, condicion_iva: str) -> Regimen | None:
    """El régimen de la Tasa Comercial (arts. 19 a 21). None: todavía no se sabe."""
    if especial:
        return Regimen(especial)
    return {
        CondicionIva.MONOTRIBUTO.value: Regimen.MONOTRIBUTO,
        CondicionIva.RESPONSABLE_INSCRIPTO.value: Regimen.GENERAL,
    }.get(condicion_iva)


PAGA_POR_ARCA = frozenset({Modalidad.LOCAL.value, Modalidad.KIOSCO.value})


def encuadre(
    modalidad: str, especial: str, zona: str, condicion_iva: str, categoria_monotributo: str
) -> str:
    """«Monotributo, categoría C», «Régimen General (Responsable Inscripto), Zona A»."""
    if modalidad not in PAGA_POR_ARCA:
        return ETIQUETAS["modalidad"][modalidad]
    regimen = regimen_de(especial, condicion_iva)
    if regimen is None:
        return ETIQUETAS_IVA.get(condicion_iva, "")
    partes = [ETIQUETA_REGIMEN[regimen]]
    if regimen is Regimen.MONOTRIBUTO and categoria_monotributo:
        partes.append(f"categoría {categoria_monotributo}")
    if regimen not in SIN_ZONA and zona:
        partes.append(f"Zona {zona}")
    return ", ".join(partes)


def falta_contribuyente(d: DatosContribuyente) -> list[str]:
    con_cuit = len(d.documento) == 11
    inscripto = bool(d.condicion_iva) and d.condicion_iva != CondicionIva.SIN_INSCRIPCION
    return _faltan(
        ("CUIT", inscripto and not con_cuit),
        ("Condición ante el IVA", not d.condicion_iva),
        (
            "Categoría de monotributo",
            d.condicion_iva == CondicionIva.MONOTRIBUTO and not d.categoria_monotributo,
        ),
        ("Naturaleza jurídica", bool(d.razon_social) and not d.naturaleza),
        ("Representante", bool(d.razon_social) and not d.representante),
        ("Domicilio real", not d.real.completo),
        ("Celular o correo", not (d.celular or d.correo)),
    )


def falta_inmueble(d: DatosInmueble) -> list[str]:
    return _faltan(
        ("Domicilio", not d.partes.completo),
        ("Edificado o baldío", not d.tipo),
        ("Categoría", not d.categoria),
        ("Unidades resultantes", bool(d.subdivision) and d.unidades_resultantes is None),
    )


def falta_comercio(d: DatosComercio, condicion_iva: str) -> list[str]:
    por_arca = d.modalidad in PAGA_POR_ARCA
    regimen = regimen_de(d.regimen, condicion_iva)
    con_zona = d.modalidad == Modalidad.KIOSCO or (
        por_arca and regimen is not None and regimen not in SIN_ZONA
    )
    fijo = d.modalidad == Modalidad.LOCAL
    return _faltan(
        ("Rubro", not d.rubro),
        ("Domicilio", fijo and not d.partes.completo),
        ("Nomenclatura del inmueble", fijo and not d.nomenclatura),
        ("Condición ante el IVA del contribuyente", por_arca and not (regimen or condicion_iva)),
        ("Zona", con_zona and not d.zona),
        ("Inicio de actividades", d.inicio_el is None),
        ("Fecha de inscripción municipal", d.inscripto_el is None),
        ("Superficie del local", fijo and d.superficie is None),
        (
            "Ingresos declarados",
            por_arca and regimen in CON_INGRESOS and d.ingresos is None,
        ),
        ("Matrícula", regimen is Regimen.EDUCATIVO and d.alumnos is None),
        ("Vencimiento de la concesión", d.modalidad == Modalidad.KIOSCO and not d.concesion_hasta),
    )


def _faltan(*condiciones: tuple[str, bool]) -> list[str]:
    return [que for que, falta in condiciones if falta]


# --- Archivos ----------------------------------------------------------------------------------

_OFFICE = "application/vnd.openxmlformats-officedocument."
EXCEL, WORD = f"{_OFFICE}spreadsheetml.sheet", f"{_OFFICE}wordprocessingml.document"
A_LA_VISTA = frozenset({"application/pdf", "image/jpeg", "image/png", "image/webp"})
_OLE = {"xls": "application/vnd.ms-excel", "doc": "application/msword"}


@dataclass(frozen=True, slots=True)
class Archivo:
    nombre: str
    tipo: str
    contenido: bytes


def _tipo(nombre: str, contenido: bytes) -> str | None:
    """El tipo real, por lo que tiene adentro y no por cómo se llama."""
    if contenido.startswith(b"%PDF-"):
        return "application/pdf"
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
        return "image/webp"
    if contenido.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return _OLE.get(nombre.rpartition(".")[2].lower())
    if contenido.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(contenido)) as z:
                partes = z.namelist()
        except zipfile.BadZipFile:
            return None
        if any(p.lower().endswith("vbaproject.bin") for p in partes):
            raise RentasInvalida(f"{nombre}: no se aceptan archivos con macros.")
        if "xl/workbook.xml" in partes:
            return EXCEL
        if "word/document.xml" in partes:
            return WORD
    return None


def validar_archivo(nombre: str, contenido: bytes, maximo_mb: int) -> Archivo:
    limpio = re.sub(r"[^\w.\- ]", "_", nombre.strip())[-150:] or "archivo"
    if not contenido:
        raise RentasInvalida(f"{limpio}: el archivo está vacío.")
    if len(contenido) > maximo_mb * 1024 * 1024:
        raise RentasInvalida(f"{limpio}: el archivo supera {maximo_mb} MB.")
    tipo = _tipo(limpio, contenido)
    if tipo is None:
        raise RentasInvalida(f"{limpio}: se aceptan PDF, fotos (JPG, PNG o WebP), Excel y Word.")
    return Archivo(limpio, tipo, contenido)
