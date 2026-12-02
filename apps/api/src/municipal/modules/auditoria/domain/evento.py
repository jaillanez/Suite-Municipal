"""Evento de auditoría: quién hizo qué, sobre qué registro y cuándo.

Es de solo agregado. Un evento no se modifica ni se borra; una corrección es un evento nuevo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

_LARGO_MAXIMO = {"accion": 80, "entidad": 80, "entidad_id": 80, "actor_id": 120}


class EventoInvalido(ValueError):
    """Faltan datos obligatorios o exceden el largo admitido."""


@dataclass(frozen=True, slots=True)
class EventoAuditoria:
    ocurrido_en: datetime
    actor_id: str
    accion: str
    entidad: str
    entidad_id: str | None = None
    datos: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.ocurrido_en.tzinfo is None:
            raise EventoInvalido("ocurrido_en debe tener zona horaria")
        for campo in ("actor_id", "accion", "entidad"):
            if not str(getattr(self, campo)).strip():
                raise EventoInvalido(f"{campo} es obligatorio")
        for campo, largo in _LARGO_MAXIMO.items():
            valor = getattr(self, campo)
            if valor is not None and len(valor) > largo:
                raise EventoInvalido(f"{campo} supera {largo} caracteres")
