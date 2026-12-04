"""Reglas del libro banco, la conciliación y la caja (sin base de datos)."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.planilla import es_xlsx, leer_xlsx
from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    Candidato,
    Tipo,
    con_signo,
    leer_extracto,
    leer_filas,
    leer_importe,
    leer_importe_firmado,
    leer_saldo,
    leer_tipo_manual,
    mismo_comprobante,
    proponer_grupos,
    proponer_pares,
    resumir,
    sugerir_tipo,
    transferencia_propia,
    validar_grupo,
    validar_periodo,
)
from municipal.modules.caja.domain.reglas import (
    CajaInvalida,
    arqueo,
    exigir_efectivo_disponible,
    validar_cheque,
    validar_documento,
)

D = Decimal


@pytest.mark.parametrize(
    ("texto", "valor"),
    [("1.234,56", "1234.56"), ("1234,5", "1234.50"), ("1234.56", "1234.56"), ("1.000", "1000.00")],
)
def test_leer_importe(texto: str, valor: str) -> None:
    assert leer_importe(texto) == D(valor)


@pytest.mark.parametrize("texto", ["0", "-5", "abc", "1,234"])
def test_leer_importe_invalido(texto: str) -> None:
    with pytest.raises(BancoInvalido):
        leer_importe(texto if texto != "1,234" else "1,2345")


def test_saldos_y_signos() -> None:
    assert leer_saldo("-1.500,00") == D("-1500.00")
    assert leer_saldo("(250,00)") == D("-250.00")
    assert leer_importe_firmado("-350") == D("-350.00")
    with pytest.raises(BancoInvalido):
        leer_importe_firmado("0")
    assert con_signo("egreso", D("10")) == D("-10")


def test_tipo_manual() -> None:
    assert leer_tipo_manual("debito_bancario") == Tipo.DEBITO_BANCARIO
    for malo in ("pago", "transferencia_salida", "x", ""):
        with pytest.raises(BancoInvalido):
            leer_tipo_manual(malo)


def test_periodo() -> None:
    hoy = date(2026, 12, 4)
    validar_periodo(date(2026, 11, 1), date(2026, 11, 30), hoy)
    with pytest.raises(BancoInvalido):
        validar_periodo(date(2026, 11, 30), date(2026, 11, 1), hoy)
    with pytest.raises(BancoInvalido):
        validar_periodo(date(2026, 12, 1), date(2026, 12, 31), hoy)


def test_extracto_con_debito_y_credito() -> None:
    texto = (
        "Fecha;Descripción;Referencia;Débito;Crédito\n"
        "01/11/2026;COMISION;;1.500,00;\n"
        "\n"
        "02/11/2026;TRANSF RECIBIDA;55;;20.000,00\n"
    )
    renglones = leer_extracto(texto)
    assert [(r.fecha.day, r.importe, r.comprobante) for r in renglones] == [
        (1, D("-1500.00"), ""),
        (2, D("20000.00"), "55"),
    ]


def test_extracto_con_importe_y_tabulaciones() -> None:
    texto = "FECHA\tCONCEPTO\tIMPORTE\n2026-11-03\tIMP LEY 25413\t-350,00\n"
    (r,) = leer_extracto(texto)
    assert r.importe == D("-350.00") and r.concepto == "IMP LEY 25413"


@pytest.mark.parametrize(
    ("texto", "mensaje"),
    [
        ("", "Pegá"),
        ("solo una columna\n1", "títulos"),
        ("Concepto;Importe\nX;1", "títulos"),
        ("Fecha;Concepto\n01/11/2026;X", "títulos"),
        ("Fecha;Importe\n32/11/2026;1", "Fila 2"),
        ("Fecha;Débito;Crédito\n01/11/2026;1;1", "Fila 2"),
        ("Fecha;Importe\n", "renglones"),
    ],
)
def test_extracto_invalido(texto: str, mensaje: str) -> None:
    with pytest.raises(BancoInvalido, match=mensaje):
        leer_extracto(texto)


def test_extracto_con_encabezado_del_banco_saldos_y_pie() -> None:
    texto = (
        "\ufeffBANCO DE PRUEBA - EXTRACTO\n"
        "TITULAR;MUNICIPALIDAD DE PRUEBA\n"
        "PERIODO;01/11/2026;30/11/2026\n"
        "SALDO_INICIAL;1000,00\n"
        "\n"
        "FECHA;CONCEPTO;IMPORTE;SALDO\n"
        "01/11/2026;SALDO ANTERIOR;;1000,00\n"
        "02/11/26;TRANSF RECIBIDA;500,00;1500,00\n"
        "03/11/26;COMISION;-100,00;1400,00\n"
        "SALDO_FINAL;1400,00\n"
    )
    renglones = leer_extracto(texto)
    assert [(r.fila, r.importe) for r in renglones] == [(8, D("500.00")), (9, D("-100.00"))]


def test_extracto_del_mas_nuevo_al_mas_viejo_y_formato_ingles() -> None:
    texto = (
        "Fecha,Descripción,Débito,Crédito,Saldo\n"
        '03/11/2026,COMISION,100.00,,"1,400.00"\n'
        '02/11/2026,TRANSF RECIBIDA,,"1,500.00","1,500.00"\n'
    )
    assert [r.importe for r in leer_extracto(texto)] == [D("-100.00"), D("1500.00")]


def test_extracto_con_saldo_que_no_cierra() -> None:
    texto = (
        "Fecha;Concepto;Importe;Saldo\n"
        "02/11/2026;A;500,00;1500,00\n"
        "03/11/2026;B;-100,00;1300,00\n"
        "04/11/2026;C;-100,00;1200,00\n"
    )
    with pytest.raises(BancoInvalido, match="Fila 3: el saldo no cierra.*no se cargó nada"):
        leer_extracto(texto)


def _xlsx(filas: list[list[object]]) -> bytes:
    """Planilla mínima armada a mano, como la que exporta un banco."""
    textos: list[str] = []
    celdas = []
    for i, fila in enumerate(filas, start=1):
        xs = []
        for j, v in enumerate(fila):
            ref = f"{chr(65 + j)}{i}"
            if v is None:
                continue
            if isinstance(v, str):
                textos.append(v)
                xs.append(f'<c r="{ref}" t="s"><v>{len(textos) - 1}</v></c>')
            else:
                xs.append(f'<c r="{ref}"><v>{v}</v></c>')
        celdas.append(f'<row r="{i}">{"".join(xs)}</row>')
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    archivos = {
        "xl/workbook.xml": f'<workbook xmlns="{m}" xmlns:r="{r}"><sheets>'
        '<sheet name="Movimientos" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships"><Relationship Id="rId1" Type="x" '
        'Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/sharedStrings.xml": f'<sst xmlns="{m}">'
        + "".join(f"<si><t>{t}</t></si>" for t in textos)
        + "</sst>",
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{m}"><sheetData>{"".join(celdas)}'
        "</sheetData></worksheet>",
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as z:
        for nombre, contenido in archivos.items():
            z.writestr(nombre, contenido)
    return salida.getvalue()


def test_extracto_en_excel() -> None:
    datos = _xlsx(
        [
            ["BANCO DE PRUEBA S.A. — Extracto"],
            ["Saldo inicial: 1,000.00"],
            [],
            ["Fecha", "Descripción", "Débito", "Crédito", "Saldo"],
            ["01/11/2026", "COMISION", 100.10000000000001, None, 899.9],
            [46328, "TRANSF RECIBIDA", None, 600, 1499.9],
            [None, "SALDO FINAL AL 30/11/2026", None, None, 1499.9],
        ]
    )
    assert es_xlsx(datos)
    renglones = leer_filas(leer_xlsx(datos))
    assert [(r.fila, r.fecha, r.importe) for r in renglones] == [
        (5, date(2026, 11, 1), D("-100.10")),
        (6, date(2026, 11, 2), D("600.00")),
    ]


def test_excel_ilegible() -> None:
    with pytest.raises(BancoInvalido, match="Excel"):
        leer_xlsx(b"PK\x03\x04 no es un zip")


def test_mismo_comprobante() -> None:
    assert mismo_comprobante("Cheque 00012345", "12345")
    assert not mismo_comprobante("", "")
    assert not mismo_comprobante("Transf. A", "B")


def test_proponer_pares() -> None:
    d = date(2026, 11, 10)
    renglones = [
        Candidato("r1", d, D("-1500"), ""),
        Candidato("r2", d, D("-100"), "Cheque 9"),
        Candidato("r3", d, D("-100"), ""),  # ambiguo: dos movimientos de $ 100
        Candidato("r4", date(2026, 12, 1), D("50"), ""),  # fuera de la tolerancia
    ]
    movimientos = [
        Candidato("m1", date(2026, 11, 8), D("-1500"), ""),
        Candidato("m2", d, D("-100"), "Cheque 0009"),
        Candidato("m3", d, D("-100"), ""),
        Candidato("m4", d, D("-100"), ""),
        Candidato("m5", date(2026, 11, 1), D("50"), ""),
    ]
    pares = proponer_pares(renglones, movimientos, 5)
    assert set(pares) == {("r1", "m1"), ("r2", "m2")}


def test_resumen() -> None:
    r = resumir(
        saldo_libro=D("87650"),
        ingresos_pendientes=D("0"),
        egresos_pendientes=D("30000"),
        saldo_inicial_extracto=D("100000"),
        suma_renglones=D("17650"),
        saldo_final_extracto=D("117650"),
    )
    assert r.concilia and r.saldo_ajustado == D("117650.00")
    r = resumir(
        saldo_libro=D("87650"),
        ingresos_pendientes=D("0"),
        egresos_pendientes=D("0"),
        saldo_inicial_extracto=D("100000"),
        suma_renglones=D("17000"),
        saldo_final_extracto=D("117650"),
    )
    assert not r.concilia and not r.extracto_cuadra and r.diferencia == D("30000.00")


def test_arqueo() -> None:
    a = arqueo(
        fondo_inicial=D("5000"),
        cobrado_efectivo=D("1500"),
        depositado_efectivo=D("1500"),
        contado=D("4900"),
    )
    assert (a.esperado, a.diferencia) == (D("5000.00"), D("-100.00"))
    assert (
        arqueo(fondo_inicial=D("0"), cobrado_efectivo=D("1"), depositado_efectivo=D("0")).diferencia
        is None
    )
    with pytest.raises(CajaInvalida, match=r"\$ 6\.500,00"):
        exigir_efectivo_disponible(D("6500"), D("7000"))


def test_datos_del_cobro() -> None:
    assert validar_documento("20-27350028-7") == "20273500287"
    assert validar_documento("") == ""
    with pytest.raises(CajaInvalida):
        validar_documento("12")
    assert validar_cheque(" Banco  Nación ", "00012345") == ("Banco Nación", "00012345")
    with pytest.raises(CajaInvalida):
        validar_cheque("Banco", "")


def test_proponer_grupos() -> None:
    hoy = date(2026, 11, 10)
    renglones = [
        Candidato("lote", hoy, D("-300.00"), ""),  # dos pagos debitados juntos
        Candidato("p1", hoy, D("80.00"), ""),  # un depósito acreditado en dos partes
        Candidato("p2", hoy, D("20.00"), ""),
    ]
    movimientos = [
        Candidato("pago-a", hoy, D("-100.00"), ""),
        Candidato("pago-b", hoy, D("-200.00"), ""),
        Candidato("deposito", hoy, D("100.00"), ""),
    ]
    assert proponer_grupos(renglones, movimientos, 3) == [
        (["lote"], ["pago-a", "pago-b"]),
        (["p1", "p2"], ["deposito"]),
    ]
    # Si hay dos combinaciones posibles, no se propone nada.
    dudoso = [
        *movimientos,
        Candidato("pago-c", hoy, D("-150.00"), ""),
        Candidato("pago-d", hoy, D("-150.00"), ""),
    ]
    assert (["lote"], ["pago-a", "pago-b"]) not in proponer_grupos(renglones, dudoso, 3)
    # Fuera de la tolerancia de días, tampoco.
    lejos = [Candidato(m.id, date(2026, 11, 1), m.importe, "") for m in movimientos]
    assert proponer_grupos(renglones, lejos, 3) == []


def test_validar_grupo() -> None:
    validar_grupo([D("-300.00")], [D("-100.00"), D("-200.00")])
    with pytest.raises(BancoInvalido, match="No suman"):
        validar_grupo([D("-300.00")], [D("-100.00")])
    with pytest.raises(BancoInvalido, match="no varios con varios"):
        validar_grupo([D("-1.00"), D("-2.00")], [D("-2.00"), D("-1.00")])
    with pytest.raises(BancoInvalido, match="al menos"):
        validar_grupo([], [D("1.00")])


@pytest.mark.parametrize(
    ("concepto", "monto", "tipo"),
    [
        ("TRANSF RECIBIDA MERCADO NORTE", "100", Tipo.TRANSFERENCIA_RECIBIDA),
        ("CRED TRANSF 20304050", "100", Tipo.TRANSFERENCIA_RECIBIDA),
        ("INTERESES PLAZO FIJO", "100", Tipo.CREDITO_BANCARIO),
        ("DEPOSITO EFECTIVO", "100", Tipo.DEPOSITO),
        ("COMISION MANT CTA", "-100", Tipo.DEBITO_BANCARIO),
        ("ALGO RARO", "100", None),
        ("TRANSF A CTA PROPIA", "100", None),
    ],
)
def test_sugerir_tipo(concepto: str, monto: str, tipo: Tipo | None) -> None:
    assert sugerir_tipo(concepto, D(monto)) == tipo


def test_transferencia_propia() -> None:
    assert transferencia_propia("TRANSF A CTA PROPIA")
    assert transferencia_propia("Transferencia entre cuentas")
    assert not transferencia_propia("TRANSF RECIBIDA PROVEEDURIA")
