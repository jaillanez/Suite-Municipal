"""Resumen en PDF del Banco San Juan y libro banco del sistema anterior.

Los datos son **ficticios**: copian el formato de los archivos reales de octubre de 2026 (que no
están en el repositorio), con nombres «PRUEBA», CUIT inventados e importes de prueba.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.libro_anterior import leer_libro_anterior
from municipal.modules.bancos.domain.pdf import es_pdf, texto_pdf
from municipal.modules.bancos.domain.planilla import leer_xlsx
from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    Candidato,
    Sentido,
    Tipo,
    leer_filas,
    proponer_grupos,
    proponer_pares,
    sugerir_tipo,
    transferencia_propia,
)
from municipal.modules.bancos.domain.resumen_banco import elegir, leer_resumenes
from tests.unit.test_bancos_caja_reglas import _xlsx

D = Decimal
CUIT_MUNICIPIO = "30000000007"  # ficticio


def _hoja(n: int, desde: str, hasta: str, lineas: list[str]) -> list[str]:
    return [
        f"{'':>140}Hoja: {n}",
        "",
        f"       PRUEBA MUNICIPALIDAD{'':<45}Periodo del {desde} al {hasta}",
        f"       CALLE FALSA 123{'':<50}RESUMEN QUINCENAL: CUENTA CORRIENTE",
        "",
        " MOVIMIENTOS DE CUENTA CORRIENTE:  999/1-018",
        "   Fecha                                     Concepto                    Debito"
        "              Credito                Saldo",
        *lineas,
        "",
        "30500009442",
        "Av. Siempreviva 742                 Home Banking            Sucursales",
    ]


def _mov(fecha: str, concepto: str, debito: str, credito: str, saldo: str) -> str:
    return f"  {fecha}     {concepto:<60}{debito:>14}{credito:>20}{saldo:>20}"


PRIMERA = _hoja(
    1,
    "01/10/26",
    "15/10/26",
    [
        f"{'':15}SALDO DEL PERIODO ANTERIOR{'':>60}1.000,00",
        _mov("30/09/26", "FV COM CONVENIO RECAUDAC NRO.0000000001", "10,00", "", "990,00"),
        _mov("01/10/26", "CR POR DEBIN NRO.0000000002", "", "500,00", "1.490,00"),
        f"{'':15}VAR-PRUEBA VECINA UNO 27000000001",
        _mov("02/10/26", "DB TR BEE PROPIO HON/FACT NRO.0000000003", "1.200,00", "", "290,00"),
        f"{'':15}VAR-PRUEBA PROVEEDOR S.A. 30000000011",
        "   >>> SALDO AL CIERRE DE CUENTA CORRIENTE: 999/1-018" + f"{'':>50}290,00",
    ],
)
SEGUNDA = _hoja(
    2,
    "16/10/26",
    "30/10/26",
    [
        f"{'':15}SALDO DEL PERIODO ANTERIOR{'':>60}290,00",
        _mov("16/10/26", "CR TRANS INM HOME BANKING NRO.0000000004", "", "2.000,00", "2.290,00"),
        f"{'':15}PRUEBA MUNICIPALIDAD {CUIT_MUNICIPIO}",
        _mov("20/10/26", "I.V.A. NRO.0000000005", "2,10", "", "2.287,90"),
        "   >>> SALDO AL CIERRE DE CUENTA CORRIENTE: 999/1-018" + f"{'':>50}2.287,90",
    ],
)
TEXTO = "\n".join(PRIMERA + [""] + SEGUNDA)


def _pdf(lineas: list[str]) -> bytes:
    """PDF mínimo con letra de ancho fijo, una línea de texto por renglón (como el del banco)."""

    def esc(t: str) -> str:
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    flujo = "BT /F1 6 Tf 8 TL 10 800 Td " + " ".join(f"({esc(x)}) Tj T*" for x in lineas) + " ET"
    objetos = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 842] "
        "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(flujo)} >>\nstream\n{flujo}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    salida = b"%PDF-1.4\n"
    posiciones = []
    for i, o in enumerate(objetos, start=1):
        posiciones.append(len(salida))
        salida += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(salida)
    salida += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    for p in posiciones:
        salida += f"{p:010d} 00000 n \n".encode()
    salida += (
        f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return salida


def test_resumen_en_dos_quincenas() -> None:
    r1, r2 = leer_resumenes(TEXTO)
    assert (r1.cuenta, r1.desde, r1.hasta) == ("999/1-018", date(2026, 10, 1), date(2026, 10, 15))
    assert (r1.saldo_inicial, r1.saldo_final, r2.saldo_final) == (D("1000"), D("290"), D("2287.90"))
    # El signo sale del saldo; el número de comprobante se separa; el detalle se suma al concepto.
    assert [(x.fecha, x.importe, x.comprobante) for x in r1.renglones] == [
        (date(2026, 9, 30), D("-10.00"), "0000000001"),
        (date(2026, 10, 1), D("500.00"), "0000000002"),
        (date(2026, 10, 2), D("-1200.00"), "0000000003"),
    ]
    assert r1.renglones[1].concepto == "CR POR DEBIN · VAR-PRUEBA VECINA UNO 27000000001"
    assert r1.renglones[0].concepto == "FV COM CONVENIO RECAUDAC"  # el pie no es detalle
    e = elegir([r1, r2], numero_cuenta="999/1", desde=date(2026, 10, 1), hasta=date(2026, 10, 31))
    assert (e.saldo_inicial, e.saldo_final, len(e.renglones)) == (D("1000"), D("2287.90"), 5)
    assert [x.fila for x in e.renglones] == [1, 2, 3, 4, 5]
    solo = elegir([r1, r2], numero_cuenta="", desde=date(2026, 10, 16), hasta=date(2026, 10, 31))
    assert (solo.saldo_inicial, len(solo.renglones)) == (D("290"), 2)


def test_resumen_que_no_cierra_o_no_corresponde() -> None:
    roto = TEXTO.replace("1.490,00", "1.491,00")
    with pytest.raises(BancoInvalido, match="Renglón 2 del resumen .* no cierra"):
        leer_resumenes(roto)
    cierre = TEXTO.replace(f"{'':>50}2.287,90", f"{'':>50}2.287,91")
    with pytest.raises(BancoInvalido, match="cierra con"):
        leer_resumenes(cierre)
    with pytest.raises(BancoInvalido, match="No se reconoce el resumen"):
        leer_resumenes("Un PDF cualquiera\nsin movimientos")
    rs = leer_resumenes(TEXTO)
    with pytest.raises(BancoInvalido, match="es de la cuenta 999/1-018"):
        elegir(rs, numero_cuenta="123/4", desde=date(2026, 10, 1), hasta=date(2026, 10, 31))
    with pytest.raises(BancoInvalido, match="no cae dentro del período"):
        elegir(rs, numero_cuenta="999/1", desde=date(2026, 11, 1), hasta=date(2026, 11, 30))


def test_importe_menor_a_un_peso_sin_cero() -> None:
    # El banco escribe «,99» (sin el cero); antes ese renglón se perdía y el saldo no cerraba.
    lineas = _hoja(
        1,
        "01/06/26",
        "15/06/26",
        [
            f"{'':15}SALDO DEL PERIODO ANTERIOR{'':>60}100,00",
            _mov("10/06/26", "CR POR DEBIN NRO.0000000010", "", ",99", "100,99"),
            f"{'':15}VAR-PRUEBA MUNICIPALIDAD {CUIT_MUNICIPIO}",
            _mov("10/06/26", "I.V.A. NRO.0000000011", ",21", "", "100,78"),
            _mov("10/06/26", "CR TRANS INM HOME BANKING NRO.12", "", "9.000,00", "9.100,78"),
            "   >>> SALDO AL CIERRE DE CUENTA CORRIENTE: 999/1-018" + f"{'':>50}9.100,78",
        ],
    )
    (r,) = leer_resumenes("\n".join(lineas))
    assert [x.importe for x in r.renglones] == [D("0.99"), D("-0.21"), D("9000.00")]
    assert r.saldo_final == D("9100.78")


def test_pdf_de_verdad() -> None:
    datos = _pdf(PRIMERA + SEGUNDA)
    assert es_pdf(datos)
    rs = leer_resumenes(texto_pdf(datos))
    assert [len(r.renglones) for r in rs] == [3, 2]
    assert rs[1].renglones[0].concepto.endswith(CUIT_MUNICIPIO)
    with pytest.raises(BancoInvalido, match="no es un PDF"):
        texto_pdf(b"hola")
    with pytest.raises(BancoInvalido, match="No se pudo leer el PDF"):
        texto_pdf(b"%PDF-1.4\nesto no es un pdf")


def test_sugerencias_con_los_conceptos_del_banco() -> None:
    assert sugerir_tipo("CR POR DEBIN · VAR-PRUEBA", D("1")) == Tipo.TRANSFERENCIA_RECIBIDA
    assert sugerir_tipo("CR BOTON PAGO DE ASJ A EN", D("1")) == Tipo.TRANSFERENCIA_RECIBIDA
    assert sugerir_tipo("I.V.A.", D("-1")) == Tipo.DEBITO_BANCARIO
    propia = f"CR TRANS INM HOME BANKING · PRUEBA MUNICIPALIDAD {CUIT_MUNICIPIO}"
    assert transferencia_propia(propia, CUIT_MUNICIPIO)
    assert sugerir_tipo(propia, D("1"), CUIT_MUNICIPIO) is None
    assert not transferencia_propia(propia)  # sin el CUIT configurado no se sabe
    # Un pago a un proveedor no es una transferencia propia aunque el CUIT sea otro.
    assert not transferencia_propia("DB TR BEE PROPIO HON/FACT · VAR-X 30000000011", CUIT_MUNICIPIO)
    assert transferencia_propia("CRE INTERBA CTAS PROPIAS")


LIBRO = [
    ["Fecha Pago", "Tipo", "Comprob.", "Proveedor", "Exped", "Fec.Emision", "Debe", "Haber",
     "Fec.Concil.", "imp.acred."],
    [46296, "DEBITOS VARIOS", 10000000001, "RECAUD PRUEBA", None, 46296, 500, 0, "0000/00/00", 0],
    [46297, "Transferencia a Cta.", 7001, "PRUEBA PROVEEDOR S.A.", 1232026, 46297, 0, 700,
     46297, 700],
    [46297, "Transferencia a Cta.", 7002, "PRUEBA PROVEEDOR S.A.", 1232026, 46297, 0, 500, None, 0],
    [46310, "Comisiones Bancarias", 8001, "TESORERIA MUNICIPAL", None, 46310, 0, 2.1, None, 0],
]  # fmt: skip


def test_libro_del_sistema_anterior() -> None:
    movs = leer_libro_anterior(leer_xlsx(_xlsx(LIBRO)))
    assert [(m.fila, m.fecha, m.sentido, m.importe, m.comprobante) for m in movs] == [
        (2, date(2026, 10, 1), Sentido.INGRESO, D("500.00"), "10000000001"),
        (3, date(2026, 10, 2), Sentido.EGRESO, D("700.00"), "7001"),
        (4, date(2026, 10, 2), Sentido.EGRESO, D("500.00"), "7002"),
        (5, date(2026, 10, 15), Sentido.EGRESO, D("2.10"), "8001"),
    ]
    assert movs[1].concepto == "Transferencia a Cta. · PRUEBA PROVEEDOR S.A. · Exp. 1232026"
    # Si lo suben como extracto, se avisa dónde va.
    with pytest.raises(BancoInvalido, match="libro banco del sistema anterior"):
        leer_filas(leer_xlsx(_xlsx(LIBRO)))
    malo = [LIBRO[0], [46296, "X", 1, "Y", None, 46296, 5, 5, None, 0]]
    with pytest.raises(BancoInvalido, match="Fila 2: tiene que tener importe en Debe o en Haber"):
        leer_libro_anterior(leer_xlsx(_xlsx(malo)))
    with pytest.raises(BancoInvalido, match="faltan las columnas"):
        leer_libro_anterior([["Fecha", "Importe"]])


def test_conciliacion_por_nombre_del_proveedor() -> None:
    """El banco debita en un renglón dos pagos al mismo proveedor; y entre dos pagos del mismo
    importe, el nombre del detalle dice cuál es."""
    dia = date(2026, 10, 2)
    renglones = [
        Candidato(
            "r1", dia, D("-1200"), "1", "DB TR BEE PROPIO HON/FACT · VAR-PRUEBA PROVEEDOR S.A."
        ),
        Candidato("r2", dia, D("-300"), "2", "DB TR BEE PROPIO HON/FACT · VAR-OTRA FIRMA SRL"),
    ]
    movimientos = [
        Candidato("m1", dia, D("-700"), "7001", "Transferencia a Cta. · PRUEBA PROVEEDOR S.A."),
        Candidato("m2", dia, D("-500"), "7002", "Transferencia a Cta. · PRUEBA PROVEEDOR S.A."),
        Candidato("m3", dia, D("-300"), "7003", "Transferencia a Cta. · OTRA FIRMA SRL"),
        Candidato("m4", dia, D("-300"), "7004", "Transferencia a Cta. · TERCERA COSA"),
    ]
    assert proponer_pares(renglones, movimientos, 5) == [("r2", "m3")]
    libres = [m for m in movimientos if m.id != "m3"]
    assert proponer_grupos([renglones[0]], libres, 5) == [(["r1"], ["m1", "m2"])]
    # Sin nombres que coincidan, dos candidatos del mismo importe quedan para elegir a mano.
    sin_nombre = [Candidato("r", dia, D("-300"), "", "DB TR BEE PROPIO HON/FACT")]
    assert proponer_pares(sin_nombre, movimientos[2:], 5) == []
