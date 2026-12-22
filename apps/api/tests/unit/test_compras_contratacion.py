"""Reglas de los tipos de contratación. Los importes son inventados: no salen de ninguna norma."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from municipal.modules.compras.domain.contratacion import (
    ClaseGarantia,
    Oferente,
    Regla,
    Tipo,
    articulos_en_comun,
    clave_articulo,
    faltan_garantias,
    hay_control,
    leer_importe,
    leer_porcentaje,
    observaciones,
    regla_vigente,
    sugerir,
    validar_dias_repetidos,
    validar_regla,
)
from municipal.modules.compras.domain.reglas import CompraInvalida

D = date(2026, 1, 1)


def _tipo(nombre: str, **regla: object) -> Tipo:
    return Tipo(uuid4(), nombre, Regla(D, **regla) if regla else None)  # type: ignore[arg-type]


DIRECTA = _tipo("Directa", tope=Decimal("1000.00"))
CONCURSO = _tipo("Concurso", tope=Decimal("5000.00"), minimo_presupuestos=3)
LICITACION = _tipo("Licitación", sin_tope=True, lleva_pliego=True)
SIN_VALORES = _tipo("Urgencia")
TIPOS = [LICITACION, CONCURSO, SIN_VALORES, DIRECTA]


@pytest.mark.parametrize(
    ("total", "esperado"),
    [("0.01", DIRECTA), ("1000.00", DIRECTA), ("1000.01", CONCURSO), ("5000.01", LICITACION)],
)
def test_sugiere_el_menor_tope_donde_entra(total: str, esperado: Tipo) -> None:
    assert sugerir(TIPOS, Decimal(total)) == esperado


def test_sin_topes_o_sin_importe_no_sugiere() -> None:
    assert sugerir([SIN_VALORES], Decimal(1)) is None and not hay_control([SIN_VALORES])
    assert sugerir(TIPOS, None) is None and hay_control(TIPOS)
    assert sugerir([DIRECTA], Decimal("1000.01")) is None
    # Un tipo que solo pide un mínimo de presupuestos no se sugiere ni obliga a elegir tipo.
    solo_minimo = _tipo("PRUEBA", minimo_presupuestos=2)
    assert sugerir([solo_minimo], Decimal(1)) is None and not hay_control([solo_minimo])


def test_rige_la_ultima_regla_que_ya_empezo() -> None:
    vieja, nueva = Regla(D, tope=Decimal(1)), Regla(date(2026, 7, 1), tope=Decimal(2))
    assert regla_vigente([nueva, vieja], date(2026, 6, 30)) == vieja
    assert regla_vigente([vieja, nueva], date(2026, 7, 1)) == nueva
    assert regla_vigente([vieja, nueva], date(2025, 12, 31)) is None


@pytest.mark.parametrize(
    "regla",
    [
        Regla(D),
        Regla(D, tope=Decimal(1), sin_tope=True),
        Regla(D, minimo_presupuestos=0),
        Regla(D, minimo_presupuestos=13),
        Regla(D, tope=Decimal(1), garantia_oferta_pct=Decimal(5)),
        Regla(D, tope=Decimal(1), garantia_cumplimiento_pct=Decimal(5)),
    ],
)
def test_regla_invalida(regla: Regla) -> None:
    with pytest.raises(CompraInvalida):
        validar_regla(regla)


def test_lectura_de_valores() -> None:
    assert leer_importe("$ 1.500.000", "el tope") == Decimal("1500000.00")
    assert leer_importe(" ", "el tope") is None
    assert leer_porcentaje("2,5 %", "el porcentaje") == Decimal("2.50")
    for malo in ("0", "-1", "1,234", "mil"):
        with pytest.raises(CompraInvalida):
            leer_importe(malo, "el tope")
    for malo in ("0", "100,01", "1,234"):
        with pytest.raises(CompraInvalida):
            leer_porcentaje(malo, "el porcentaje")
    assert validar_dias_repetidos(None) is None and validar_dias_repetidos(365) == 365
    for dias in (0, 366):
        with pytest.raises(CompraInvalida):
            validar_dias_repetidos(dias)


def test_observaciones_al_adjudicar() -> None:
    def ver(tipo: Tipo, total: str, **k: object) -> list[str]:
        datos = {"justificado": False, "presupuestos": 3, "pliegos": 1, "garantias": []}
        return observaciones(tipo, total=Decimal(total), **{**datos, **k})  # type: ignore[arg-type]

    assert ver(CONCURSO, "5000.00") == []
    assert "pasa el tope" in ver(CONCURSO, "5000.01")[0]
    assert ver(CONCURSO, "5000.01", justificado=True) == []
    assert "al menos 3" in ver(CONCURSO, "10", presupuestos=2)[0]
    assert "pliego" in ver(LICITACION, "99999", pliegos=0)[0]
    assert ver(SIN_VALORES, "99999", presupuestos=0, pliegos=0) == []


def test_garantias_que_faltan() -> None:
    a, b = Oferente(uuid4(), "A", Decimal("1000.10")), Oferente(uuid4(), "B", Decimal("200.00"))
    cinco = Decimal("5.00")
    r = faltan_garantias(ClaseGarantia.OFERTA, cinco, [a, b], {a.proveedor_id: Decimal("50.00")})
    # 5 % de 1.000,10 = 50,005: se redondea a 50,01.
    assert r == [
        "La garantía de oferta de A es de $ 50,00 y corresponden $ 50,01.",
        "Falta la garantía de oferta de B ($ 10,00).",
    ]
    justa = {a.proveedor_id: Decimal("50.01"), b.proveedor_id: Decimal("10.00")}
    assert faltan_garantias(ClaseGarantia.OFERTA, cinco, [a, b], justa) == []
    # Sin porcentaje cargado alcanza con que esté.
    assert faltan_garantias(ClaseGarantia.OFERTA, None, [a], {a.proveedor_id: Decimal(1)}) == []


def test_mismo_articulo_escrito_distinto() -> None:
    assert clave_articulo("  RESMA de papel, A4 ") == clave_articulo("Resma de Papel A4")
    assert articulos_en_comun(["Café molido", "Azúcar"], ["cafe MOLIDO.", "Yerba"]) == [
        "Café molido"
    ]
    assert articulos_en_comun(["..."], ["--"]) == []
