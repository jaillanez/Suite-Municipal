"""Planilla de Tesorería con los cobros ya emparejados. Importes ficticios."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from municipal.modules.bancos.domain.planilla import leer_hojas, leer_xlsx
from municipal.modules.bancos.domain.planilla_conciliacion import (
    DelBanco,
    DelLibro,
    Linea,
    emparejar,
    leer_lineas,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido
from tests.unit.test_bancos_caja_reglas import _xlsx

DIC, ENE, ENE2, FEB = date(2025, 12, 12), date(2026, 1, 9), date(2026, 1, 12), date(2026, 2, 2)
NETOS: dict[object, D | None] = {"neto": D("3.5695")}


def _serie(d: date) -> str:
    return f"{(d - date(1899, 12, 30)).days}.00"


def _banco(i: object, f: date, importe: str, canal: str = "total", libre: bool = True) -> DelBanco:
    return DelBanco(i, f, D(importe), canal, libre)


def _libro(i: object, f: date, importe: str, canal: str = "total", libre: bool = True) -> DelLibro:
    return DelLibro(i, f, D(importe), canal, libre)


def test_lee_las_dos_formas_de_hoja() -> None:
    lineas, avisos = leer_lineas(
        [
            [
                ["contable", "extracto"],
                [_serie(ENE2), _serie(ENE), "551231.47", "", _serie(ENE2), "PRUEBA", "1944461.20"],
                [_serie(ENE2), "12/12/2025", "300912.433"],
                [_serie(ENE2), _serie(DIC)],
                ["Lo marcado está en el extracto"],
            ],
            # 46050 es un importe, aunque como número también sería una fecha.
            [
                ["parte", "contable", "extracto"],
                [_serie(ENE2), "46050.00", "44406.25", _serie(FEB)],
            ],
            [["otra cosa"]],
        ]
    )
    assert lineas == [
        Linea(ENE2, ENE, D("551231.47")),
        Linea(ENE2, DIC, D("300912.43")),
        Linea(ENE2, FEB, D("44406.25"), D("46050.00")),
    ]
    assert avisos == ["Hoja 1, fila 4: falta una fecha o un importe. No se tomó."]


def test_planilla_sin_cobros() -> None:
    with pytest.raises(BancoInvalido, match="No se reconocen"):
        leer_lineas([[["Fecha", "Concepto"], ["hola", "1"]]])


def test_hojas_de_un_xlsx() -> None:
    datos = _xlsx([["a", 1]])
    assert leer_hojas(datos) == [leer_xlsx(datos)]


def test_arma_el_cobro_con_partes_juntas_y_un_error_de_tipeo() -> None:
    """El banco acreditó juntas dos filas de diciembre, y una de enero difiere en 30 centavos."""
    r = emparejar(
        [
            Linea(ENE2, ENE, D("551231.77")),
            Linea(ENE2, DIC, D("1372347.99")),
            Linea(ENE2, DIC, D("20881.80")),
        ],
        [_banco(1, ENE, "551231.47"), _banco(2, DIC, "1393229.79"), _banco(3, DIC, "500.00")],
        # El mismo cobro cargado dos veces: los depósitos van al primero.
        [_libro("a", ENE2, "1944461.20"), _libro("b", ENE2, "1944461.20")],
        NETOS,
    )
    (x,) = r.listos
    assert (x.cobro, x.depositos, x.diferencia) == ("a", (2, 1), D("-0.06"))
    assert [(c.planilla, c.banco) for c in x.corregidos] == [(D("551231.77"), D("551231.47"))]
    assert r.avisos == [] and r.ya_conciliados == 0


def test_dos_cobros_del_mismo_dia() -> None:
    r = emparejar(
        [Linea(ENE2, ENE, D(x)) for x in ("100.10", "200.20", "300.35")],
        [_banco(i, ENE, x) for i, x in enumerate(("100.10", "200.20", "300.35"))],
        [_libro("a", ENE2, "300.30"), _libro("b", ENE2, "300.35")],
        NETOS,
    )
    assert {x.cobro: x.depositos for x in r.listos} == {"a": (1, 0), "b": (2,)}


def test_ya_conciliado_no_pasa_a_la_copia() -> None:
    r = emparejar(
        [Linea(ENE2, ENE, D("100.10"))],
        [_banco(1, ENE, "100.10", libre=False)],
        [_libro("a", ENE2, "100.10", libre=False), _libro("b", ENE2, "100.10")],
        NETOS,
    )
    assert (r.listos, r.ya_conciliados, r.avisos) == ([], 1, [])


def test_lo_que_no_coincide_es_un_aviso() -> None:
    r = emparejar(
        [Linea(ENE2, ENE, D("100.10")), Linea(ENE2, DIC, D("50.00"))],
        [_banco(1, ENE, "100.10")],
        [_libro("a", ENE2, "150.10")],
        NETOS,
    )
    assert r.listos == []
    assert "no está entre los del banco" in r.avisos[0] and "12/12/2025" in r.avisos[0]
    assert "no dan el importe" in r.avisos[1]


def test_cobro_con_comision_de_otro_mes() -> None:
    lineas = [
        Linea(ENE2, FEB, D("6943.00"), D("7200.00")),
        Linea(ENE2, FEB, D("5000.00"), D("6600.00")),
        Linea(ENE2, FEB, D("10.00"), D("11.00")),
    ]
    banco = [_banco(1, FEB, "6943.00", "neto"), _banco(2, FEB, "5000.00", "neto")]
    libro = [_libro("a", ENE2, "7200.00", "neto"), _libro("b", ENE2, "6600.00", "neto")]
    r = emparejar(lineas, banco, libro, NETOS)
    (x,) = r.listos
    assert (x.cobro, x.depositos, x.diferencia, x.es_comision) == ("a", (1,), D("257.00"), True)
    assert "no es la comisión" in r.avisos[0] and "no está ese cobro" in r.avisos[1]
    # Dos filas iguales no usan dos veces el mismo depósito.
    assert len(emparejar(lineas[:1] * 2, banco, libro, NETOS).listos) == 1
    # Sin porcentaje cargado, vale lo que dice la planilla.
    assert len(emparejar(lineas, banco, libro, {"neto": None}).listos) == 2
    # El cobro ya se concilió con otro depósito.
    ocupado = [_libro("a", ENE2, "7200.00", "neto", libre=False)]
    r = emparejar(lineas[:1], banco, ocupado, NETOS)
    assert r.listos == [] and "ya está conciliado con otro" in r.avisos[0]
