"""Extractos de otros bancos: Excel del Banco Nación (.xls) y del Santander (.xlsx), y resumen en
PDF del BBVA.

Los datos son **ficticios**: copian el formato de los archivos reales de octubre de 2026 (que no
están en el repositorio), con cuentas, conceptos e importes de prueba.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from municipal.modules.bancos.domain.pdf import texto_pdf
from municipal.modules.bancos.domain.planilla import es_xls, leer_planilla, leer_xls
from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    RenglonLeido,
    _controlar_saldos,
    cuenta_del_encabezado,
    leer_filas,
)
from municipal.modules.bancos.domain.resumen_bbva import es_resumen_bbva, leer_resumen_bbva
from municipal.modules.bancos.domain.resumen_santander import (
    es_resumen_santander,
    leer_resumenes_santander,
)
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_bancos_resumen_pdf import _pdf

D = Decimal
NACION_XLS = Path(__file__).parent / "datos" / "nacion_ficticio.xls"


# --- Banco Nación: Excel 97-2003 (.xls) --------------------------------------------------------


def test_excel_viejo_del_banco_nacion() -> None:
    datos = NACION_XLS.read_bytes()
    assert es_xls(datos)
    filas = leer_planilla(datos)
    assert filas[0] == ["Banco Nación", "[BNA + Empresas]"]
    assert filas[5] == ["Fecha", "Comprobante", "Concepto", "Monto", "Saldo"]
    renglones = leer_filas(filas)
    # Importes con «$» y coma decimal; del más nuevo al más viejo; el saldo de cada fila es el de
    # antes del movimiento.
    assert [(r.fecha, r.comprobante, r.concepto, r.importe) for r in renglones] == [
        (date(2026, 10, 30), "0004", "I.V.A. BASE", D("-21.00")),
        (date(2026, 10, 30), "0003", "COMIS. PRUEBA", D("-100.00")),
        (date(2026, 10, 15), "0002", "CREDITO PRUEBA", D("500.00")),
    ]
    assert cuenta_del_encabezado(filas) == ""  # el Excel del Nación no dice la cuenta


def test_excel_viejo_roto() -> None:
    with pytest.raises(BancoInvalido, match="No se pudo leer el archivo de Excel"):
        leer_xls(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
    with pytest.raises(BancoInvalido, match="demasiado grande"):
        leer_xls(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * (6 * 1024 * 1024))


# --- Santander: Excel (.xlsx) con encabezado y la hora de descarga al pie ----------------------

SANTANDER: list[list[object]] = [
    [],
    [],
    ["Últimos Movimientos"],
    [],
    ["Cuenta corriente en Pesos Nro. 999-000001/1"],
    [],
    [
        "Fecha",
        "Suc. Origen",
        "Desc. Sucursal",
        "Cod. Operativo",
        "Referencia",
        "Concepto",
        "Importe",
        "Saldo",
    ],
    [46326, 0, "Casa Central", 1253, 17000001, "Credito transf prueba", 100.5, 1150.5],
    [46325, 567, "Sucursal Prueba", 3898, 15781, "Comision prueba", -50, 1050],
    [46325, 0, "Casa Central", 4806, 128753, "Transferencia recibida prueba", 1000, 1100],
    [],
    [46336.866099537037],  # día y hora en que se bajó el archivo
]


def test_excel_del_santander() -> None:
    filas = leer_planilla(_xlsx(SANTANDER))
    assert cuenta_del_encabezado(filas) == "999-000001/1"
    renglones = leer_filas(filas)
    assert [(r.fecha, r.comprobante, r.importe) for r in renglones] == [
        (date(2026, 10, 31), "17000001", D("100.50")),  # la referencia, sin «.00»
        (date(2026, 10, 30), "15781", D("-50.00")),
        (date(2026, 10, 30), "128753", D("1000.00")),
    ]
    assert renglones[0].concepto == "Credito transf prueba"


def test_saldo_que_no_cierra_de_ninguna_forma() -> None:
    def r(importe: str) -> RenglonLeido:
        return RenglonLeido(date(2026, 10, 1), "x", "", D(importe), 1)

    with pytest.raises(BancoInvalido, match="el saldo no cierra"):
        _controlar_saldos([r("10"), r("20"), r("30")], [D("10"), D("31"), D("60")])
    # Cada una de las formas aceptadas pasa.
    _controlar_saldos([r("10"), r("20")], [D("10"), D("30")])  # viejo a nuevo
    _controlar_saldos([r("20"), r("10")], [D("30"), D("10")])  # nuevo a viejo
    _controlar_saldos([r("10"), r("20")], [D("0"), D("10")])  # viejo a nuevo, saldo de antes
    _controlar_saldos([r("20"), r("10")], [D("10"), D("0")])  # nuevo a viejo, saldo de antes


# --- BBVA: resumen en PDF ----------------------------------------------------------------------


def _bbva(cuentas: list[tuple[str, str, list[str], str]], *, mes: str = "OCTUBRE") -> list[str]:
    salida = [
        "Resumen",
        "Institucional",
        "PRUEBA MUNICIPALIDAD",
        "Banco BBVA Argentina S.A. - IVA Responsable Inscripto",
        "DETALLE",
        "Movimientos en cuentas",
    ]
    for numero, anterior, movimientos, cierre in cuentas:
        salida += [
            f"CC $ {numero} (Cta.Cte.Bancaria) - Iva-Exento",
            "FECHA ORIGEN CONCEPTO DÉBITO CRÉDITO SALDO",
            f"SALDO ANTERIOR {anterior}",
            *movimientos,
            f"SALDO AL 30 DE {mes} {cierre}",
            "TOTAL MOVIMIENTOS -1,00 1,00",
        ]
    salida += ["Transferencias", "RECIBIDAS (información al: 02/11/2026)"]
    return salida


UNA = (
    "999-000002/2",
    "1.000,00",
    [
        "05/10 D 569 DEBITO POR PAGO PRUEBA -400,00 600,00",
        "06/10 D ACRED. CUPONES PRUEBA    00001-0000000001 50,00 650,00",
        "16/10 D 569 DEBITO POR PAGO PRUEBA -700,00 -50,00",
        "16/10 D 733 TRANSFERENCIA 2.000,00 1.950,00",
    ],
    "1.950,00",
)


def test_resumen_del_bbva() -> None:
    texto = "\n".join(_bbva([UNA]))
    assert es_resumen_bbva(texto)
    e = leer_resumen_bbva(
        texto, numero_cuenta="999-000002/2", desde=date(2026, 10, 1), hasta=date(2026, 10, 31)
    )
    assert (e.cuenta, e.hasta, e.saldo_inicial, e.saldo_final) == (
        "999-000002/2",
        date(2026, 10, 30),
        D("1000.00"),
        D("1950.00"),
    )
    assert [(r.fecha, r.concepto, r.importe, r.fila) for r in e.renglones] == [
        (date(2026, 10, 5), "569 DEBITO POR PAGO PRUEBA", D("-400.00"), 1),
        (date(2026, 10, 6), "ACRED. CUPONES PRUEBA 00001-0000000001", D("50.00"), 2),
        (date(2026, 10, 16), "569 DEBITO POR PAGO PRUEBA", D("-700.00"), 3),  # en descubierto
        (date(2026, 10, 16), "733 TRANSFERENCIA", D("2000.00"), 4),
    ]


def test_resumen_del_bbva_en_pdf() -> None:
    datos = _pdf(_bbva([UNA]))
    texto = texto_pdf(datos, columnas=False)
    assert "MOVIMIENTOS DE CUENTA CORRIENTE" not in texto_pdf(datos)
    e = leer_resumen_bbva(
        texto, numero_cuenta="", desde=date(2026, 10, 1), hasta=date(2026, 10, 31)
    )
    assert len(e.renglones) == 4


def test_resumen_del_bbva_que_no_cierra_o_no_corresponde() -> None:
    texto = "\n".join(_bbva([UNA]))
    octubre: dict[str, date] = {"desde": date(2026, 10, 1), "hasta": date(2026, 10, 31)}
    with pytest.raises(BancoInvalido, match="Renglón 2 del resumen .* no cierra"):
        leer_resumen_bbva(
            texto.replace("50,00 650,00", "50,00 651,00"), numero_cuenta="", **octubre
        )
    with pytest.raises(BancoInvalido, match="cierra con"):
        leer_resumen_bbva(
            texto.replace("OCTUBRE 1.950,00", "OCTUBRE 1.951,00"), numero_cuenta="", **octubre
        )
    with pytest.raises(BancoInvalido, match="es de la cuenta 999-000002/2"):
        leer_resumen_bbva(texto, numero_cuenta="123-4", **octubre)
    with pytest.raises(BancoInvalido, match="no cae dentro del período"):
        leer_resumen_bbva(
            texto, numero_cuenta="", desde=date(2026, 11, 1), hasta=date(2026, 11, 30)
        )
    with pytest.raises(BancoInvalido, match="No se reconoce el resumen del BBVA"):
        leer_resumen_bbva("Movimientos en cuentas\nnada", numero_cuenta="", **octubre)


def test_resumen_del_bbva_con_dos_cuentas_y_cambio_de_anio() -> None:
    otra = ("999-000003/3", "0,00", ["10/12 C 100 DEPOSITO PRUEBA 5,00 5,00"], "5,00")
    texto = "\n".join(_bbva([UNA, otra], mes="DICIEMBRE"))
    # La conciliación es de enero: diciembre es del año anterior. Hay que saber cuál cuenta es.
    enero: dict[str, date] = {"desde": date(2026, 12, 1), "hasta": date(2027, 1, 31)}
    with pytest.raises(BancoInvalido, match="trae las cuentas"):
        leer_resumen_bbva(texto, numero_cuenta="", **enero)
    e = leer_resumen_bbva(texto, numero_cuenta="999-000003/3", **enero)
    assert (e.hasta, [r.fecha for r in e.renglones]) == (date(2026, 12, 30), [date(2026, 12, 10)])


# --- Santander: resumen en PDF -----------------------------------------------------------------


def _santander(movimientos: list[str], *, inicial: str = "$ 1.000,00", final: str) -> list[str]:
    return [
        "Desde: 01/04/26",
        "Hasta: 30/04/26",
        "Banco Santander Argentina S.A. es una sociedad anónima",
        "Cuenta Corriente Nº 999-000009/9  CBU: 0000000000000000000000",
        "Fecha Comprobante Movimiento Débito Crédito Saldo en cuenta",
        "01/04/26 Saldo Inicial $ 0,00",
        "No tenés movimientos en pesos este período.",
        "Cuenta Corriente Nº 999-000001/1  CBU: 0000000000000000000001",
        "Fecha Comprobante Movimiento Débito Crédito Saldo en cuenta",
        f"01/04/26 Saldo Inicial {inicial}",
        *movimientos,
        " Total $ 0,00",
        f" Saldo total {final}",
        "Cambio de comisiones",
        "Cheque mostrador $ 13.140,00 según su uso",
    ]


SANTANDER_PDF = _santander(
    [
        "01/04/26 11000001 Credito transf prueba ",
        "De empresa de prueba / - var / 30000000007",
        "$ 100,50 $ 1.100,50",
        "2 -  30",
        "Cuenta Corriente Nº 999-000001/1  CBU: 0000000000000000000001",
        "Fecha Comprobante Movimiento Débito Crédito Saldo en cuenta",
        "02/04/26 Pago de prueba $ 1.200,50 -$ 100,00",
        "03/04/26 77 Recaud. prueba $ 50,00 -$ 50,00",
        "30/04/26 Transferencia prueba $ 350,00 $ 300,00",
    ],
    final="$ 300,00",
)


def test_resumen_del_santander() -> None:
    texto = "\n".join(SANTANDER_PDF)
    assert es_resumen_santander(texto)
    (r,) = leer_resumenes_santander(texto, numero_cuenta="999-000001/1")
    assert (r.cuenta, r.desde, r.hasta) == ("999-000001/1", date(2026, 4, 1), date(2026, 4, 30))
    assert (r.saldo_inicial, r.saldo_final) == (D("1000.00"), D("300.00"))
    assert [(x.fecha, x.comprobante, x.concepto, x.importe) for x in r.renglones] == [
        (
            date(2026, 4, 1),
            "11000001",
            "Credito transf prueba De empresa de prueba / - var / 30000000007",
            D("100.50"),
        ),
        (date(2026, 4, 2), "", "Pago de prueba", D("-1200.50")),  # queda en descubierto
        (date(2026, 4, 3), "77", "Recaud. prueba", D("50.00")),
        (date(2026, 4, 30), "", "Transferencia prueba", D("350.00")),
    ]


def test_resumen_del_santander_en_pdf() -> None:
    texto = texto_pdf(_pdf(["Desde: 01/04/26", "Banco Santander"]), columnas=False)
    assert not es_resumen_santander(texto)  # sin movimientos no se toma como resumen


@pytest.mark.parametrize(
    ("movimientos", "final", "mensaje"),
    [
        (["01/04/26 Pago $ 10,00 $ 995,00"], "$ 995,00", "el saldo no cierra"),
        (["01/04/26 Pago $ 10,00 $ 990,00"], "$ 900,00", "no se cargó nada"),
        (["01/04/26 Pago $ 10,00 $ 990,00", "suelto"], "$ 990,00", "no se puede leer"),
        (["01/04/26 Pago sin importe"], "$ 1.000,00", "no se cargó nada"),
        (["31/02/26 Pago $ 10,00 $ 990,00"], "$ 990,00", "no es válida"),
    ],
)
def test_resumen_del_santander_que_no_cierra(
    movimientos: list[str], final: str, mensaje: str
) -> None:
    with pytest.raises(BancoInvalido, match=mensaje):
        leer_resumenes_santander("\n".join(_santander(movimientos, final=final)))


def test_resumen_del_santander_cortado() -> None:
    with pytest.raises(BancoInvalido, match="falta el saldo al cierre"):
        leer_resumenes_santander("\n".join(SANTANDER_PDF[:-3]))
    with pytest.raises(BancoInvalido, match="falta el período"):
        leer_resumenes_santander("\n".join(SANTANDER_PDF[2:]))
