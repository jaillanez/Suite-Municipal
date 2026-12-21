from __future__ import annotations

import logging
import secrets

import pytest

from municipal.shared.infrastructure.logging import redactar
from municipal.shared.infrastructure.registro_accesos import proteger_registro


@pytest.mark.parametrize(
    "ruta",
    [
        "/api/v1/publico/cotizaciones/{}",
        "/api/v1/publico/cotizaciones/{}/no-cotiza",
        "/api/v1/publico/proveedores/seguimiento/{}",
    ],
)
def test_el_enlace_personal_no_queda_en_el_log(ruta: str, caplog: pytest.LogCaptureFixture) -> None:
    proteger_registro()
    token = secrets.token_urlsafe(32)
    registro = logging.getLogger("uvicorn.access")
    registro.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.INFO, logger="uvicorn.access"):
            registro.info('%s - "%s %s HTTP/%s" %d', "x", "GET", ruta.format(token), "1.1", 200)
    finally:
        registro.removeHandler(caplog.handler)
    assert token not in caplog.text
    assert ruta.format("***") in caplog.text
    # El log de errores, que escribe la ruta que falló, también lo tapa.
    assert redactar(f"Error en {ruta.format(token)}") == f"Error en {ruta.format('***')}"
