"""Quién es quién en Rentas. Datos ficticios."""

from __future__ import annotations

import pytest

from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.contribuyente import clave, es_empresa, se_parecen


def test_clave_une_dni_y_cuit() -> None:
    assert clave("00.000.001") == clave("20-00000001-9") == clave("0000001") == "00000001"
    assert clave("30-00000000-1") == "30000000001"
    assert es_empresa(clave("30-00000000-1")) and not es_empresa(clave("20-00000001-9"))
    with pytest.raises(RentasInvalida):
        clave("12")


@pytest.mark.parametrize(
    ("uno", "otro", "parecidos"),
    [
        ("PRUEBA, José Ángel", "prueba jose", True),
        ("José Prueba", "PRUEBA JOSE", True),
        ("PRUEBA JOSE", "PRUEBA JOSEFA", False),
        ("PRUEBA", "PRUEBA JOSE", False),  # solo el apellido no alcanza
        ("PRUEBA JOSE LUIS", "PRUEBA JOSE MARIA", False),
        ("NUÑEZ ANA", "NUNEZ ANA", False),
        ("", "", False),
    ],
)
def test_nombres_parecidos(uno: str, otro: str, parecidos: bool) -> None:
    assert se_parecen(uno, otro) is parecidos
    assert se_parecen(otro, uno) is parecidos
