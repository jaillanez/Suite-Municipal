from __future__ import annotations

from decimal import Decimal

import pytest

from municipal.modules.identidad.domain.actor import Actor, Permiso, Rol
from municipal.modules.presupuesto.domain.reglas import (
    PresupuestoInvalido,
    calcular_costo,
    motivo_obligatorio,
    sugerido,
    validar_anio,
    validar_pauta,
    variacion_porcentual,
)


def test_costo_anual_es_cantidad_por_frecuencia_por_unitario() -> None:
    # 200 litros por mes a $ 1.500: 200 × 12 × 1.500.
    costo = calcular_costo(Decimal("200"), Decimal("1500"), Decimal("12"))
    assert costo.cantidad_anual == Decimal("2400.00")
    assert costo.total == Decimal("3600000.00")


def test_costo_redondea_al_centavo() -> None:
    # 2,5 × 0,33 = 0,825: mitad hacia arriba.
    costo = calcular_costo(Decimal("2.5"), Decimal("0.33"), Decimal("1"))
    assert costo.total == Decimal("0.83")


def test_costo_manual_exige_motivo() -> None:
    with pytest.raises(PresupuestoInvalido, match="Explicá"):
        calcular_costo(Decimal("1"), Decimal("10"), Decimal("1"), Decimal("500"), "")
    costo = calcular_costo(
        Decimal("1"), Decimal("10"), Decimal("1"), Decimal("500"), "Presupuesto del proveedor"
    )
    assert costo.total == Decimal("500.00")


@pytest.mark.parametrize(
    ("cantidad", "unitario", "mult"),
    [
        (Decimal("-1"), Decimal("1"), Decimal("1")),
        (Decimal("1"), Decimal("-1"), Decimal("1")),
        (Decimal("1"), Decimal("1"), Decimal("0")),
    ],
)
def test_costo_rechaza_negativos_y_frecuencia_cero(
    cantidad: Decimal, unitario: Decimal, mult: Decimal
) -> None:
    with pytest.raises(PresupuestoInvalido):
        calcular_costo(cantidad, unitario, mult)


def test_sugerido_aplica_la_pauta() -> None:
    assert sugerido(Decimal("1000000"), Decimal("25")) == Decimal("1250000.00")
    assert sugerido(Decimal("0"), Decimal("25")) == Decimal("0.00")
    assert sugerido(Decimal("100.01"), Decimal("33.33")) == Decimal("133.34")


def test_variacion_sin_base_no_tiene_porcentaje() -> None:
    assert variacion_porcentual(Decimal("150"), Decimal("100")) == Decimal("50.00")
    assert variacion_porcentual(Decimal("150"), Decimal("0")) is None


def test_pauta_y_anio_validos() -> None:
    assert validar_pauta(Decimal("30.5")) == Decimal("30.50")
    for invalida in (Decimal("-1"), Decimal("1000.01"), Decimal("NaN")):
        with pytest.raises(PresupuestoInvalido):
            validar_pauta(invalida)
    assert validar_anio(2027) == 2027
    with pytest.raises(PresupuestoInvalido):
        validar_anio(2024)


def test_motivo_obligatorio() -> None:
    with pytest.raises(PresupuestoInvalido):
        motivo_obligatorio("  ", "el motivo")
    assert motivo_obligatorio(" Falta cotización ", "el motivo") == "Falta cotización"


def test_rol_presupuesto_administra_presupuesto_y_nada_mas() -> None:
    actor = Actor("x", "X", "x@rivadavia.test", frozenset({Rol.PRESUPUESTO}))
    assert actor.permisos == {Permiso.INGRESAR, Permiso.ADMINISTRAR_PRESUPUESTO}
