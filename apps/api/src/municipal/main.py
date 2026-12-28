"""Creación de la aplicación FastAPI."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.antenas.api.rutas import router as antenas_router
from municipal.modules.asistente.api.rutas import router as asistente_router
from municipal.modules.bancos.api.armados import router as armados_router
from municipal.modules.bancos.api.correo import router as correo_router
from municipal.modules.bancos.api.diferencias import router as diferencias_router
from municipal.modules.bancos.api.rutas import router as bancos_router
from municipal.modules.bancos.api.sugerencias import router as sugerencias_router
from municipal.modules.bancos.application import programador
from municipal.modules.caja.api.rutas import router as caja_router
from municipal.modules.compras.api.contratacion import router as compras_contratacion_router
from municipal.modules.compras.api.cotizacion import router as compras_cotizacion_router
from municipal.modules.compras.api.cotizacion import (
    router_publico as cotizaciones_publico_router,
)
from municipal.modules.compras.api.informes import router as compras_informes_router
from municipal.modules.compras.api.rutas import router as compras_router
from municipal.modules.compras.api.tablero import router as compras_tablero_router
from municipal.modules.configuracion.api.rutas import router_publico as publico_router
from municipal.modules.contabilidad.api.diario import router as diario_router
from municipal.modules.contabilidad.api.rutas import router as contabilidad_router
from municipal.modules.declaraciones.api.rutas import router as declaraciones_router
from municipal.modules.expedientes.api.rutas import config_router as expedientes_config_router
from municipal.modules.expedientes.api.rutas import firma_router as expedientes_firma_router
from municipal.modules.expedientes.api.rutas import router as expedientes_router
from municipal.modules.flota.api.rutas import router as flota_router
from municipal.modules.flota.api.rutas import router_publico as flota_publico_router
from municipal.modules.gasto.api.rutas import router as gasto_router
from municipal.modules.habilitaciones.api.comercio import router as comercio_router
from municipal.modules.habilitaciones.api.inspector import router as inspector_router
from municipal.modules.habilitaciones.api.inspector import (
    router_integracion as derivaciones_router,
)
from municipal.modules.habilitaciones.api.inspector import (
    router_publico as credencial_router,
)
from municipal.modules.habilitaciones.api.rutas import router as habilitaciones_router
from municipal.modules.habilitaciones.api.rutas import (
    router_publico as habilitaciones_publico_router,
)
from municipal.modules.habilitaciones.api.sitio_comercio import router as sitio_comercio_router
from municipal.modules.identidad.api.rutas import router as sesion_router
from municipal.modules.portal.api.rutas import router as portal_router
from municipal.modules.presupuesto.api.rutas import router as presupuesto_router
from municipal.modules.proveedores.api.inscripcion import router as inscripcion_router
from municipal.modules.proveedores.api.inscripcion import router_publico as proveedores_publico
from municipal.modules.proveedores.api.rutas import router as proveedores_router
from municipal.modules.rentas.api.registro import router as registro_rentas_router
from municipal.modules.rentas.api.rutas import router as rentas_router
from municipal.modules.tesoreria.api.rutas import router as tesoreria_router
from municipal.shared.api.errores import registrar_manejadores
from municipal.shared.infrastructure.database import cerrar_engine, get_session
from municipal.shared.infrastructure.logging import configurar_logging
from municipal.shared.infrastructure.registro_accesos import proteger_registro

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def crear_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configurar_logging(cfg.debug)
    proteger_registro()

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI) -> AsyncIterator[None]:
        async with programador.en_marcha(cfg.correo_lectura_programada):
            yield
        await cerrar_engine()

    app = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        lifespan=ciclo_de_vida,
        # La documentación interactiva de la API no se publica en producción.
        docs_url=None if cfg.environment == "prod" else "/docs",
        redoc_url=None,
        openapi_url=None if cfg.environment == "prod" else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    registrar_manejadores(app)
    app.include_router(sesion_router)
    app.include_router(publico_router)
    app.include_router(proveedores_router)
    app.include_router(inscripcion_router)
    app.include_router(proveedores_publico)
    app.include_router(contabilidad_router)
    app.include_router(diario_router)
    app.include_router(presupuesto_router)
    app.include_router(expedientes_router)
    app.include_router(expedientes_config_router)
    app.include_router(expedientes_firma_router)
    app.include_router(compras_router)
    app.include_router(compras_tablero_router)
    app.include_router(compras_informes_router)
    app.include_router(compras_contratacion_router)
    app.include_router(compras_cotizacion_router)
    app.include_router(cotizaciones_publico_router)
    app.include_router(gasto_router)
    app.include_router(tesoreria_router)
    app.include_router(asistente_router)
    app.include_router(bancos_router)
    app.include_router(diferencias_router)
    app.include_router(armados_router)
    app.include_router(sugerencias_router)
    app.include_router(correo_router)
    app.include_router(caja_router)
    app.include_router(flota_router)
    app.include_router(flota_publico_router)
    # Antes que Habilitaciones: si no, «/{id_habilitacion}» se queda con sus direcciones.
    app.include_router(comercio_router)
    app.include_router(inspector_router)
    app.include_router(credencial_router)
    app.include_router(derivaciones_router)
    app.include_router(habilitaciones_router)
    app.include_router(habilitaciones_publico_router)
    app.include_router(sitio_comercio_router)
    app.include_router(declaraciones_router)
    app.include_router(portal_router)
    app.include_router(antenas_router)
    app.include_router(rentas_router)
    app.include_router(registro_rentas_router)

    @app.get("/health", tags=["salud"])
    async def salud() -> dict[str, str]:
        return {"estado": "ok"}

    @app.get("/health/db", tags=["salud"])
    async def salud_db(session: SessionDep) -> dict[str, str]:
        try:
            await session.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            raise HTTPException(503, "La base de datos no está disponible") from exc
        return {"estado": "ok", "base_de_datos": "ok"}

    return app


app = crear_app()
