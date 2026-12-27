from datetime import date

import pytest

from municipal.modules.rentas.domain.vigencia import fecha_de_trabajo


@pytest.mark.parametrize(
    ("hoy", "trabaja_con"),
    [
        (date(2026, 12, 28), date(2027, 1, 1)),
        (date(2027, 1, 1), date(2027, 1, 1)),
        (date(2027, 1, 2), date(2027, 1, 2)),
        (date(2028, 3, 5), date(2028, 3, 5)),
    ],
)
def test_hasta_fin_de_2026_trabaja_con_el_primer_dia_de_2027(hoy: date, trabaja_con: date) -> None:
    assert fecha_de_trabajo(hoy) == trabaja_con
