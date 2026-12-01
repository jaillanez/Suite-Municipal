from datetime import UTC, date, datetime

import pytest

from municipal.shared.domain.tiempo import fecha_local, formatear_fecha

TZ = "America/Argentina/San_Juan"


def test_fecha_local_no_se_corre_de_dia_despues_de_las_21() -> None:
    # 23:30 del 28/11 en San Juan son las 02:30 del 29/11 en UTC.
    instante = datetime(2026, 11, 29, 2, 30, tzinfo=UTC)
    assert fecha_local(instante, TZ) == date(2026, 11, 28)


def test_fecha_local_rechaza_instantes_sin_zona() -> None:
    with pytest.raises(ValueError):
        fecha_local(datetime(2026, 11, 29, 2, 30), TZ)


def test_formato_de_fecha() -> None:
    assert formatear_fecha(date(2026, 3, 5)) == "05/03/2026"
