"""Dependencias de FastAPI para exigir sesión y permisos en cada ruta."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from municipal.config import get_settings
from municipal.modules.identidad.domain.actor import Actor, Cuenta, Permiso
from municipal.modules.identidad.infrastructure.verificador import (
    TokenInvalido,
    VerificadorCuenta,
    VerificadorToken,
)

SESION_INVALIDA = "Tu sesión no es válida o venció. Ingresá de nuevo."
SIN_ACCESO = (
    "Tu usuario no tiene acceso a 1908 — Sistema de Gestión Municipal de Rivadavia. "
    "Pedilo a un administrador."
)
SIN_PERMISO = "No tenés permiso para realizar esta acción."


@lru_cache
def get_verificador() -> VerificadorToken:
    return VerificadorToken(get_settings())


@lru_cache
def get_verificador_cuenta() -> VerificadorCuenta | None:
    cfg = get_settings()
    return VerificadorCuenta(cfg) if cfg.comercio_oidc_issuer else None


def _token(request: Request) -> str:
    encabezado = request.headers.get("authorization", "")
    tipo, _, token = encabezado.partition(" ")
    if tipo.lower() != "bearer" or not token:
        raise HTTPException(401, SESION_INVALIDA, headers={"WWW-Authenticate": "Bearer"})
    return token


async def cuenta_actual(
    request: Request,
    verificador: Annotated[VerificadorCuenta | None, Depends(get_verificador_cuenta)],
) -> Cuenta:
    """La cuenta del comercio en el portal. No sirve para nada del sistema interno."""
    if verificador is None:
        raise HTTPException(404, "El portal del comercio no está disponible.")
    token = _token(request)
    try:
        return await run_in_threadpool(verificador.cuenta, token)
    except TokenInvalido as exc:
        raise HTTPException(401, SESION_INVALIDA, headers={"WWW-Authenticate": "Bearer"}) from exc


async def actor_identificado(
    request: Request, verificador: Annotated[VerificadorToken, Depends(get_verificador)]
) -> Actor:
    """Cualquiera con algún permiso, también una empresa de afuera. Solo para la sesión y para los
    módulos que controlan por su cuenta qué ve cada uno; el resto usa `actor_actual`."""
    token = _token(request)
    try:
        # La primera vez descarga las claves públicas: fuera del loop de eventos.
        actor = await run_in_threadpool(verificador.verificar, token)
    except TokenInvalido as exc:
        raise HTTPException(401, SESION_INVALIDA, headers={"WWW-Authenticate": "Bearer"}) from exc
    if not actor.permisos:
        raise HTTPException(403, SIN_ACCESO)
    return actor


async def actor_actual(actor: Annotated[Actor, Depends(actor_identificado)]) -> Actor:
    """Una persona del municipio."""
    if not actor.puede(Permiso.INGRESAR):
        raise HTTPException(403, SIN_ACCESO)
    return actor


def requiere(permiso: Permiso) -> Callable[[Actor], Awaitable[Actor]]:
    async def _dependencia(actor: Annotated[Actor, Depends(actor_actual)]) -> Actor:
        if not actor.puede(permiso):
            raise HTTPException(403, SIN_PERMISO)
        return actor

    return _dependencia


ActorDep = Annotated[Actor, Depends(actor_actual)]
IdentificadoDep = Annotated[Actor, Depends(actor_identificado)]
CuentaDep = Annotated[Cuenta, Depends(cuenta_actual)]
