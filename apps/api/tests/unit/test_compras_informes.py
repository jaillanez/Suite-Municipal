"""Cuentas de los informes de compras. Datos ficticios."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.planilla import leer_xlsx
from municipal.modules.compras.domain.informes import (
    Cumplimiento,
    Hito,
    cumplimiento,
    dias_por_paso,
    en_espera,
    resumir,
    subio_mucho,
    validar_aviso_suba,
    variacion,
)
from municipal.modules.compras.domain.reglas import CompraInvalida
from municipal.shared.domain.excel import Hoja, armar_xlsx

D = Decimal
HOY = date(2026, 12, 22)


def test_variacion_y_aviso_de_suba() -> None:
    assert variacion(D("1000"), D("1250")) == D("25.0")
    assert variacion(D("3"), D("2")) == D("-33.3")
    assert variacion(D("0"), D("10")) is None
    # 20 % justo no es más de 20 %; un centavo más, sí, aunque redondeado se vea igual.
    assert not subio_mucho(D("1000"), D("1200"), 20)
    assert subio_mucho(D("1000"), D("1200.01"), 20)
    assert not subio_mucho(D("1000"), D("9000"), None)
    assert not subio_mucho(D("0"), D("10"), 20)


@pytest.mark.parametrize("pct", [0, -1, 1001])
def test_porcentaje_del_aviso_invalido(pct: int) -> None:
    with pytest.raises(CompraInvalida):
        validar_aviso_suba(pct)


def test_dias_por_paso() -> None:
    hitos = {
        Hito.CONFIRMADO: date(2026, 12, 1),
        Hito.ADJUDICADO: date(2026, 12, 8),
        Hito.PREVENTIVA: date(2026, 12, 8),
        # Falta la factibilidad: ni ese paso ni el siguiente se pueden medir.
        Hito.INTERVENCION: date(2026, 12, 12),
        Hito.DICTAMEN: date(2026, 12, 10),  # quedó antes porque Auditoría intervino de nuevo
    }
    assert dias_por_paso(hitos) == {Hito.ADJUDICADO: 7, Hito.PREVENTIVA: 0}
    assert en_espera(hitos, HOY) == (Hito.FACTIBILIDAD, 14)
    assert en_espera({}, HOY) is None
    assert en_espera(dict.fromkeys(Hito, HOY), HOY) is None


def test_resumen_de_demoras() -> None:
    assert resumir([]) is None
    r = resumir([1, 2, 2])
    assert r is not None and (r.cantidad, r.promedio, r.maximo) == (3, D("1.7"), 2)


@pytest.mark.parametrize(
    ("limite", "completa", "cerrada", "esperado"),
    [
        (HOY, HOY, False, (Cumplimiento.A_TIEMPO, 0)),
        (date(2026, 12, 20), HOY, False, (Cumplimiento.TARDE, 2)),
        (date(2026, 12, 20), None, False, (Cumplimiento.ATRASADA, 2)),
        (HOY, None, False, (Cumplimiento.PENDIENTE, 0)),
        (HOY, None, True, (Cumplimiento.INCOMPLETA, 0)),
        (None, HOY, False, (Cumplimiento.SIN_FECHA, 0)),
        (None, None, False, (Cumplimiento.SIN_FECHA, 0)),
    ],
)
def test_cumplimiento(
    limite: date | None, completa: date | None, cerrada: bool, esperado: tuple[Cumplimiento, int]
) -> None:
    assert cumplimiento(limite, completa, cerrada=cerrada, hoy=HOY) == esperado


def test_excel_con_varias_hojas() -> None:
    contenido = armar_xlsx(
        [
            Hoja("Por «rubro» & más", [[("=1+1", 0), (D("10.5"), 0), (3, 1)]], [10, 10, 10]),
            Hoja("Detalle", [[("PRUEBA\x01 <a>", 0), (HOY, 0)]], [10, 10]),
        ]
    )
    # Un texto que empieza con «=» queda como texto, no como fórmula.
    assert leer_xlsx(contenido)[0][:3] == ["=1+1", "10.50", "3.00"]
