from datetime import UTC, datetime

import pytest

from municipal.modules.auditoria.domain.evento import EventoAuditoria, EventoInvalido


def test_evento_valido() -> None:
    evento = EventoAuditoria(datetime.now(UTC), "usuario-1", "crear", "proveedor", "42")
    assert evento.datos == {}


def test_evento_exige_zona_horaria() -> None:
    with pytest.raises(EventoInvalido):
        EventoAuditoria(datetime(2026, 1, 1), "usuario-1", "crear", "proveedor")


@pytest.mark.parametrize("campo", ["actor_id", "accion", "entidad"])
def test_evento_exige_campos_obligatorios(campo: str) -> None:
    datos = {"actor_id": "u", "accion": "crear", "entidad": "proveedor", campo: "  "}
    with pytest.raises(EventoInvalido):
        EventoAuditoria(ocurrido_en=datetime.now(UTC), **datos)


def test_evento_limita_largos() -> None:
    with pytest.raises(EventoInvalido):
        EventoAuditoria(datetime.now(UTC), "u", "a" * 81, "proveedor")
