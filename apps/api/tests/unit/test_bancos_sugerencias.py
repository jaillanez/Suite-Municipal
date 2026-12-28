"""Sugerencias para cerrar una conciliación: grupos que suman justo e importes a los que les falta
algo en pesos justos."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import Candidato
from municipal.modules.bancos.domain.sugerencias import MUCHOS, Item, casi, grupos_exactos

DIA = date(2026, 5, 20)


def _x(
    i: str, importe: str, dias: int = 0, texto: str = "PRUEBA", canal: str | None = None
) -> Item:
    return Item(Candidato(i, DIA + timedelta(days=dias), Decimal(importe), "", texto), canal)


def test_un_debito_del_banco_por_varios_pagos_y_al_reves() -> None:
    banco = [_x("cheque", "-63853.00"), _x("t1", "1200.10"), _x("t2", "98.00")]
    libro = [
        _x("l1", "-61820.00"),
        _x("l2", "-1016.50"),
        _x("l3", "-1016.50"),
        _x("total", "1298.10"),
        _x("ajeno", "-777.00"),
    ]
    assert [
        (h.renglones, sorted(map(str, h.movimientos))) for h in grupos_exactos(banco, libro)
    ] == [
        (["cheque"], ["l1", "l2", "l3"]),
        (["t1", "t2"], ["total"]),
    ]


def test_con_dos_combinaciones_o_lejos_no_se_propone() -> None:
    dudoso = [_x("a", "60.00"), _x("b", "40.00"), _x("c", "70.00"), _x("d", "30.00")]
    assert grupos_exactos([_x("r", "100.00")], dudoso) == []
    # Un día de diferencia sí; dos, no.
    partes = [_x("a", "60.11", 1), _x("b", "40.22", 1)]
    assert len(grupos_exactos([_x("r", "100.33")], partes)) == 1
    assert grupos_exactos([_x("r", "100.33", -1)], partes) == []


def test_si_algo_entra_en_dos_grupos_no_va_ninguno() -> None:
    banco = [_x("r1", "100.00"), _x("r2", "90.00")]
    libro = [_x("comun", "60.00"), _x("b", "40.00"), _x("c", "30.00")]
    assert grupos_exactos(banco, libro) == []


def test_no_mezcla_empresas_ni_personas() -> None:
    banco = [_x("r1", "60.00", canal="red"), _x("r2", "40.00")]
    assert grupos_exactos(banco, [_x("m", "100.00", canal="red")]) == []
    assert len(grupos_exactos(banco, [_x("m", "100.00")])) == 1
    pagos = [
        _x("p1", "-60.00", texto="DB TRANS · VAR-PEREZ JUAN 20111111112"),
        _x("p2", "-40.00", texto="DB TRANS · VAR-PEREZ JUAN 20111111112"),
    ]
    assert grupos_exactos(pagos, [_x("m", "-100.00", texto="GOMEZ MARIA")]) == []
    assert len(grupos_exactos(pagos, [_x("m", "-100.00", texto="PEREZ JUAN")])) == 1


def test_entre_muchos_no_busca_cuatro_partes() -> None:
    # Los impares grandes no pueden sumar 10,00 con ninguna combinación.
    relleno = [_x(f"x{i}", f"{9 + i / 1000:.2f}") for i in range(MUCHOS)]
    partes = [_x(f"p{i}", v) for i, v in enumerate(("1.01", "2.02", "3.03", "3.94"))]
    assert len(grupos_exactos([_x("r", "10.00")], partes)) == 1
    assert grupos_exactos([_x("r", "10.00")], partes + relleno) == []


def test_casi_falta_un_importe_en_pesos_justos() -> None:
    banco = [_x("haberes", "-336489600.85")]
    libro = [_x("a", "-245798404.75"), _x("b", "-45330598.05"), _x("c", "-45330598.05")]
    (h,) = casi(banco, libro)
    assert (h.renglones, h.movimientos) == (["haberes"], ["a", "b", "c"])
    assert h.diferencia == Decimal("-30000.00")
    # De a uno se ve desde los dos lados: sale una vez.
    (h,) = casi([_x("r", "2769855.88")], [_x("m", "2784855.88")])
    assert h.diferencia == Decimal("-15000.00")


def test_casi_descarta_centavos_distintos_chicos_y_otro_dia() -> None:
    assert casi([_x("r", "2769855.88")], [_x("m", "2784855.10")]) == []
    assert casi([_x("r", "27698.00")], [_x("m", "27600.00")]) == []
    assert casi([_x("r", "2769855.88")], [_x("m", "2784855.88", 1)]) == []
    assert casi([_x("r", "2769855.88")], [_x("m", "2869855.88")]) == []
