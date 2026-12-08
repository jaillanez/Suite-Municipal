"""Carga de las retenciones que practica el municipio con los valores de la normativa vigente
(pedido del municipio, 08/12/2026: «dejemos todas y con valores»).

Se cargan tres retenciones, cada una con sus conceptos, condiciones del proveedor, una versión con
su norma y fuente, y una regla por cada concepto y condición:

- Ingresos Brutos (DGR San Juan): Res. 1460-DGR-2002 y modificatorias (texto que subió el
  municipio), art. 8 según Res. 992-DGR-2020 (base mínima 1.700 unidades tributarias) y valor de
  la unidad tributaria 2026 ($ 100, Res. DGR 26/2026).
- Ganancias (ARCA): RG 830, Anexo VIII, con los montos de la RG 5423 (desde el 01/10/2023).
- SUSS (ARCA): RG 2682 (construcción), RG 1556 (limpieza) y RG 1769 (investigación y seguridad),
  con los montos de la RG 3883.

El SUSS queda apagado: el balance financiero de mayo de 2026 del municipio muestra solo
retenciones de Ingresos Brutos y Ganancias. IVA no se carga: el municipio es agente de retención
de IVA solo si ARCA lo designó (RG 18), y el balance no muestra retenciones de IVA. El
Adicional Lote Hogar tampoco: su eliminación se anunció en 2026 y no se encontró la norma ni la
alícuota vigente. Cualquier valor se cambia después desde Configuración, con una versión nueva.

Si ya existe una retención con el mismo nombre, no se toca. Al volver atrás se borran solo las que
no se usaron en ningún pago y no tienen datos de proveedores.

Revision ID: 0022_retenciones_normativa
Revises: 0021_retenciones_umbral
Create Date: 2026-12-08
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "0022_retenciones_normativa"
down_revision: str | None = "0021_retenciones_umbral"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T = "tesoreria"
FIRMA = "Carga inicial según normativa (08/12/2026)"
D = Decimal
NO = None  # «no se retiene» en las tablas de alícuotas


@dataclass
class Regla:
    alicuota: Decimal | None = None  # None: no se retiene
    tramos: list[tuple[Decimal, Decimal | None, Decimal, Decimal]] = field(default_factory=list)
    no_sujeto: Decimal = D("0")
    minimo_retencion: Decimal = D("0")
    umbral_mensual: Decimal = D("0")

    @property
    def modo(self) -> str:
        if self.tramos:
            return "escala"
        return "alicuota" if self.alicuota is not None else "no_retiene"


@dataclass
class Retencion:
    nombre: str
    organismo: str
    desde: date
    norma: str
    observaciones: str
    base: str
    acumula: bool
    base_minima: Decimal
    condiciones: list[str]
    # concepto (código, nombre) → una regla por condición, en el orden de `condiciones`
    conceptos: list[tuple[str, str, list[Regla]]]
    activa: bool = True


def _a(*alicuotas: str | None) -> list[Regla]:
    return [Regla(alicuota=D(a) if a is not None else None) for a in alicuotas]


# --- Ingresos Brutos, San Juan -----------------------------------------------------------------

_IIBB_CONDICIONES = [
    "Contribuyente local de San Juan (con constancia F-400/F-401)",
    "Convenio Multilateral (con constancia CM01)",
    "Sin constancia de inscripción (se retiene el triple)",
    "Exento o con certificado de no retención de la DGR",
]


def _iibb(local: str) -> list[Regla]:
    """Local, Convenio Multilateral (1 %), sin constancia (3 veces la local) y exento."""
    return _a(local, "1", str(D(local) * 3), NO)


IIBB = Retencion(
    nombre="Ingresos Brutos (DGR San Juan)",
    organismo="Dirección General de Rentas de San Juan",
    desde=date(2026, 1, 1),
    norma=(
        "Res. 1460-DGR-2002 y mod. (art. 9); base mínima 1.700 UT (art. 8, Res. 992-DGR-2020) "
        "× UT $ 100 (Res. DGR 26/2026)"
    ),
    observaciones=(
        "Fuentes: texto actualizado de la Res. 1460-DGR-2002 (copia de la DGR que subió el "
        "municipio); Res. 992-DGR-2020 publicada en sisanjuan.gob.ar (base mínima 1.700 unidades "
        "tributarias, desde el 01/11/2020); valor de la unidad tributaria 2026 $ 100 (Res. DGR "
        "26/2026, tomado de un listado de normas, no del Boletín Oficial: verificar). "
        "Se retiene pago por pago (art. 6) sobre el pago sin IVA (art. 7: se descuentan los "
        "conceptos que no integran la base imponible; que eso sea el IVA es interpretación). "
        "Sin constancia de inscripción: 3 veces el importe, como pago definitivo (art. 9). "
        "Excluidos (art. 4): exentos, venta de combustibles, entidades financieras, electricidad, "
        "gas, agua y telecomunicaciones, certificado de no retención, base imponible especial y "
        "transporte de personas. No cargado: Adicional Lote Hogar (Ley 5287; su eliminación se "
        "anunció en 2026 pero no se encontró la norma) ni la Res. 999/2022 (no se pudo leer)."
    ),
    base="sin_iva",
    acumula=False,
    base_minima=D("170000"),
    condiciones=_IIBB_CONDICIONES,
    conceptos=[
        ("", "General (art. 9)", _iibb("2.5")),
        ("", "Construcción (art. 9 a)", _iibb("1.5")),
        (
            "",
            "Industria manufacturera local con establecimiento en San Juan (art. 9 d)",
            _iibb("1.25"),
        ),
        (
            "",
            "Transporte de cargas radicado en San Juan con certificado Res. 1936-DGR-2008 "
            "(art. 9 e)",
            _iibb("1.5"),
        ),
        ("", "Medicamentos bajo receta, farmacias y droguerías (art. 9 f)", _iibb("0.4")),
        (
            "",
            "Excluido del régimen (art. 4: combustibles, financieras, servicios públicos, "
            "transporte de personas, base especial)",
            _a(NO, NO, NO, NO),
        ),
    ],
)

# --- Ganancias, RG 830 -------------------------------------------------------------------------

_GAN_CONDICIONES = [
    "Inscripto en Ganancias",
    "No inscripto: persona humana o sucesión indivisa",
    "No inscripto: otros sujetos",
    "Monotributista o exento",
]

_ESCALA_GENERAL = [
    (D("0"), D("8000"), D("0"), D("5")),
    (D("8000"), D("16000"), D("400"), D("9")),
    (D("16000"), D("24000"), D("1120"), D("12")),
    (D("24000"), D("32000"), D("2080"), D("15")),
    (D("32000"), D("48000"), D("3280"), D("19")),
    (D("48000"), D("64000"), D("6320"), D("23")),
    (D("64000"), D("96000"), D("10000"), D("27")),
    (D("96000"), None, D("18640"), D("31")),
]
_ESCALA_119 = [
    (D("0"), D("71000"), D("0"), D("5")),
    (D("71000"), D("142000"), D("3550"), D("9")),
    (D("142000"), D("213000"), D("9940"), D("12")),
    (D("213000"), D("284000"), D("18460"), D("15")),
    (D("284000"), D("426000"), D("29110"), D("19")),
    (D("426000"), D("568000"), D("56090"), D("23")),
    (D("568000"), D("852000"), D("88750"), D("27")),
    (D("852000"), None, D("165430"), D("31")),
]
_MIN = D("240")


def _gan(
    inscripto: Regla, humana: str, otros: str, *, minimo_no_inscripto: Decimal = _MIN
) -> list[Regla]:
    """Inscripto, no inscripto (persona humana / otros, sin monto no sujeto) y monotributista."""
    return [
        inscripto,
        Regla(alicuota=D(humana), minimo_retencion=minimo_no_inscripto),
        Regla(alicuota=D(otros), minimo_retencion=minimo_no_inscripto),
        Regla(),
    ]


GANANCIAS = Retencion(
    nombre="Ganancias (ARCA)",
    organismo="ARCA (ex AFIP)",
    desde=date(2023, 10, 1),
    norma="RG 830 (AFIP), Anexo VIII, montos según RG 5423",
    observaciones=(
        "Fuente: Anexo VIII de la RG 830 actualizado por la RG 5423 (biblioteca.arca.gob.ar, "
        "archivo A8_RG5423.pdf), vigente desde el 01/10/2023; a julio de 2026 los montos no "
        "se habían actualizado (iProfesional, 16/07/2026). Se acumula lo pagado en el mes al "
        "mismo proveedor por el mismo concepto, sobre el importe sin IVA. Importe mínimo de "
        "retención $ 240 ($ 1.020 en alquiler de inmuebles urbanos a no inscriptos). A los no "
        "inscriptos no se les descuenta monto no sujeto. No inscriptos: 28 % personas humanas y "
        "sucesiones indivisas, 25 % los demás (salvo bienes muebles: 10 %). Los conceptos 31 y "
        "32 (alquiler de inmuebles) se tomaron de una fuente secundaria (yo-facturo): verificar."
    ),
    base="sin_iva",
    acumula=True,
    base_minima=D("0"),
    condiciones=_GAN_CONDICIONES,
    conceptos=[
        (
            "78",
            "Enajenación de bienes muebles y bienes de cambio",
            _gan(Regla(alicuota=D("2"), no_sujeto=D("224000"), minimo_retencion=_MIN), "10", "10"),
        ),
        (
            "94",
            "Locaciones de obra y/o servicios no ejecutados en relación de dependencia",
            _gan(Regla(alicuota=D("2"), no_sujeto=D("67170"), minimo_retencion=_MIN), "28", "25"),
        ),
        (
            "119",
            "Profesiones liberales, oficios, síndicos, mandatarios, directores de S.A. y similares",
            _gan(
                Regla(tramos=_ESCALA_119, no_sujeto=D("160000"), minimo_retencion=_MIN), "28", "28"
            ),
        ),
        (
            "25",
            "Comisiones y otras retribuciones derivadas de la actividad de comisionista, "
            "rematador, consignatario y demás auxiliares de comercio",
            _gan(
                Regla(tramos=_ESCALA_GENERAL, no_sujeto=D("16830"), minimo_retencion=_MIN),
                "28",
                "28",
            ),
        ),
        (
            "95",
            "Transporte de carga nacional e internacional",
            _gan(
                Regla(alicuota=D("0.25"), no_sujeto=D("67170"), minimo_retencion=_MIN), "28", "25"
            ),
        ),
        (
            "30",
            "Alquileres de bienes muebles",
            _gan(Regla(alicuota=D("6"), no_sujeto=D("11200"), minimo_retencion=_MIN), "28", "25"),
        ),
        (
            "31",
            "Alquileres de inmuebles urbanos",
            _gan(
                Regla(alicuota=D("6"), no_sujeto=D("11200"), minimo_retencion=_MIN),
                "28",
                "25",
                minimo_no_inscripto=D("1020"),
            ),
        ),
        (
            "32",
            "Alquileres de inmuebles rurales",
            _gan(Regla(alicuota=D("6"), no_sujeto=D("11200"), minimo_retencion=_MIN), "28", "25"),
        ),
        ("", "Pago no comprendido en la RG 830", [Regla(), Regla(), Regla(), Regla()]),
    ],
)

# --- SUSS ---------------------------------------------------------------------------------------

SUSS = Retencion(
    nombre="SUSS (ARCA)",
    organismo="ARCA (ex AFIP)",
    desde=date(2016, 6, 1),
    norma=(
        "RG 2682 (construcción), RG 1556 (limpieza), RG 1769 (investigación y seguridad), "
        "montos RG 3883"
    ),
    observaciones=(
        "Fuentes: textos de las RG 2682, 1556 y 1769 y la RG 3883 en biblioteca.arca.gob.ar. "
        "Se retiene pago por pago sobre el importe sin IVA. Solo a proveedores que son "
        "empleadores; a quienes no tienen personal o son monotributistas no se les retiene. "
        "Construcción (RG 2682, el municipio es agente según su art. 4 c): solo obras de "
        "$ 1.500.000 o más; si la obra no llega, elegí «Actividad no comprendida». Limpieza "
        "(RG 1556): la norma habla de «los sujetos que contraten» y no nombra al Estado: "
        "interpretación. Investigación y seguridad (RG 1769): solo si lo pagado en el mes supera "
        "$ 80.000. No se aplica el mínimo de retención de $ 400 de la RG 1784 (no está claro que "
        "rija para estos regímenes)."
    ),
    base="sin_iva",
    acumula=False,
    base_minima=D("0"),
    condiciones=[
        "Empleador (con personal en relación de dependencia)",
        "Sin personal o monotributista",
    ],
    conceptos=[
        ("", "Construcción: obras de ingeniería (RG 2682)", _a("1.2", NO)),
        ("", "Construcción: obras de arquitectura u otras (RG 2682)", _a("2.5", NO)),
        ("", "Limpieza de inmuebles (RG 1556)", _a("6", NO)),
        (
            "",
            "Investigación y seguridad (RG 1769)",
            [Regla(alicuota=D("6"), umbral_mensual=D("80000")), Regla()],
        ),
        ("", "Actividad no comprendida en estos regímenes", _a(NO, NO)),
    ],
    # El balance financiero de mayo de 2026 del municipio muestra solo retenciones de Ingresos
    # Brutos (80.01.03) y Ganancias (80.01.05): el SUSS queda cargado pero apagado; se prende
    # desde Configuración si el municipio lo practica.
    activa=False,
)

RETENCIONES = (IIBB, GANANCIAS, SUSS)


def upgrade() -> None:
    con = op.get_bind()
    ahora = datetime.now(UTC)
    for r in RETENCIONES:
        if con.execute(
            sa.text(f"SELECT 1 FROM {T}.tipo_retencion WHERE nombre = :n"), {"n": r.nombre}
        ).first():
            continue
        tipo = uuid.uuid4()
        con.execute(
            sa.text(
                f"INSERT INTO {T}.tipo_retencion (id, nombre, organismo, activa, actualizado_en, "
                "actualizado_por) VALUES (:id, :n, :o, :a, :t, :f)"
            ),
            {"id": tipo, "n": r.nombre, "o": r.organismo, "a": r.activa, "t": ahora, "f": FIRMA},
        )
        version = uuid.uuid4()
        con.execute(
            sa.text(
                f"INSERT INTO {T}.retencion_version (id, tipo_id, desde, hasta, norma, "
                "observaciones, creada_por, creada_en, actualizada_por, actualizada_en) "
                "VALUES (:id, :tipo, :d, NULL, :n, :o, :f, :t, :f, :t)"
            ),
            {
                "id": version,
                "tipo": tipo,
                "d": r.desde,
                "n": r.norma,
                "o": r.observaciones,
                "f": FIRMA,
                "t": ahora,
            },
        )
        condiciones = []
        for nombre in r.condiciones:
            c = uuid.uuid4()
            condiciones.append(c)
            con.execute(
                sa.text(
                    f"INSERT INTO {T}.retencion_condicion (id, tipo_id, nombre, activo, "
                    "actualizado_por, actualizado_en) VALUES (:id, :tipo, :n, true, :f, :t)"
                ),
                {"id": c, "tipo": tipo, "n": nombre, "f": FIRMA, "t": ahora},
            )
        for codigo, nombre, reglas in r.conceptos:
            assert len(reglas) == len(condiciones), nombre
            concepto = uuid.uuid4()
            con.execute(
                sa.text(
                    f"INSERT INTO {T}.retencion_concepto (id, tipo_id, codigo, nombre, activo, "
                    "actualizado_por, actualizado_en) VALUES (:id, :tipo, :c, :n, true, :f, :t)"
                ),
                {"id": concepto, "tipo": tipo, "c": codigo, "n": nombre, "f": FIRMA, "t": ahora},
            )
            for condicion, regla in zip(condiciones, reglas, strict=True):
                id_regla = uuid.uuid4()
                con.execute(
                    sa.text(
                        f"INSERT INTO {T}.retencion_regla (id, version_id, concepto_id, "
                        "condicion_id, modo, alicuota, minimo_no_sujeto, minimo_retencion, tope, "
                        "acumula, base_minima, umbral_mensual, base, actualizado_por, "
                        "actualizado_en) VALUES (:id, :v, :cp, :cd, :m, :a, :ns, :mr, NULL, :ac, "
                        ":bm, :um, :b, :f, :t)"
                    ),
                    {
                        "id": id_regla,
                        "v": version,
                        "cp": concepto,
                        "cd": condicion,
                        "m": regla.modo,
                        "a": regla.alicuota if regla.modo == "alicuota" else None,
                        "ns": regla.no_sujeto,
                        "mr": regla.minimo_retencion,
                        "ac": r.acumula,
                        "bm": r.base_minima if regla.modo != "no_retiene" else D("0"),
                        "um": regla.umbral_mensual,
                        "b": r.base,
                        "f": FIRMA,
                        "t": ahora,
                    },
                )
                for desde, hasta, fijo, porcentaje in regla.tramos:
                    con.execute(
                        sa.text(
                            f"INSERT INTO {T}.retencion_tramo (id, regla_id, desde, hasta, fijo, "
                            "porcentaje) VALUES (:id, :r, :d, :h, :fi, :p)"
                        ),
                        {
                            "id": uuid.uuid4(),
                            "r": id_regla,
                            "d": desde,
                            "h": hasta,
                            "fi": fijo,
                            "p": porcentaje,
                        },
                    )


def downgrade() -> None:
    con = op.get_bind()
    for r in RETENCIONES:
        fila = con.execute(
            sa.text(f"SELECT id FROM {T}.tipo_retencion WHERE nombre = :n"), {"n": r.nombre}
        ).first()
        if fila is None:
            continue
        p = {"t": fila[0]}
        usada = con.execute(
            sa.text(
                f"SELECT 1 FROM {T}.retencion WHERE tipo_id = :t UNION ALL "
                f"SELECT 1 FROM {T}.proveedor_retencion WHERE tipo_id = :t UNION ALL "
                f"SELECT 1 FROM {T}.retencion_exclusion WHERE tipo_id = :t LIMIT 1"
            ),
            p,
        ).first()
        if usada:
            continue
        versiones = f"SELECT id FROM {T}.retencion_version WHERE tipo_id = :t"
        reglas = f"SELECT id FROM {T}.retencion_regla WHERE version_id IN ({versiones})"
        con.execute(sa.text(f"DELETE FROM {T}.retencion_tramo WHERE regla_id IN ({reglas})"), p)
        con.execute(
            sa.text(f"DELETE FROM {T}.retencion_regla WHERE version_id IN ({versiones})"), p
        )
        for tabla in ("retencion_version", "retencion_concepto", "retencion_condicion"):
            con.execute(sa.text(f"DELETE FROM {T}.{tabla} WHERE tipo_id = :t"), p)
        con.execute(sa.text(f"DELETE FROM {T}.tipo_retencion WHERE id = :t"), p)
