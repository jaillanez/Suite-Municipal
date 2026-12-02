from decimal import Decimal

import pytest

from municipal.shared.domain.dinero import ImporteInvalido, formatear_pesos, importe


def test_redondea_a_centavos_mitad_hacia_arriba() -> None:
    assert importe("10.005") == Decimal("10.01")
    assert importe("10.004") == Decimal("10.00")
    assert importe(Decimal("-2.345")) == Decimal("-2.35")


def test_suma_sin_error_de_precision() -> None:
    assert importe("0.1") + importe("0.2") == importe("0.3")


@pytest.mark.parametrize("valor", [0.1, True, "abc", "NaN", "Infinity"])
def test_rechaza_valores_invalidos(valor: object) -> None:
    with pytest.raises(ImporteInvalido):
        importe(valor)  # type: ignore[arg-type]


def test_rechaza_importes_fuera_de_rango() -> None:
    with pytest.raises(ImporteInvalido):
        importe("10000000000000000")


def test_formato_pesos_argentinos() -> None:
    assert formatear_pesos(Decimal("1234567.891")) == "$ 1.234.567,89"
    assert formatear_pesos(Decimal("0")) == "$ 0,00"
    assert formatear_pesos(Decimal("-1234")) == "-$ 1.234,00"
