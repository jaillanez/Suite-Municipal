# 1908 — Sistema de Gestión Municipal de Rivadavia

Nombre interno del repositorio: `suite-municipal` (paquetes, rutas, esquemas e identificadores técnicos
conservan ese nombre).

Sistema de gestión administrativa del municipio de Rivadavia (San Juan): presupuesto, contabilidad,
tesorería (órdenes de pago, bancos, caja y conciliación), compras y contrataciones, registro de
proveedores, habilitaciones comerciales y flota.

Es un sistema **separado de suite-tarjeta**, para no afectar la disponibilidad de la tarjeta de
beneficios ni del diario Riva+. Con suite-tarjeta solo se comparten los usuarios: se entra con el DNI y
la contraseña de Riva+ (ver [`docs/ingreso-rivaplus.md`](docs/ingreso-rivaplus.md)).

## Estado

**Etapa 1, base del proyecto.** Hay backend con base de datos, migraciones y auditoría de solo
agregado; ingreso con el usuario de Riva+; frontend con página
pública, menú, dashboard y configuración del municipio. Todavía no hay módulos funcionales. Detalle
en [`docs/estado.md`](docs/estado.md).

## Estructura

```
apps/api/        Backend FastAPI (Python 3.14, SQLAlchemy 2, Alembic)
apps/web/        Frontend Next.js (React, TypeScript, Tailwind)
infra/           Servicios de desarrollo (Docker): PostgreSQL, Mailpit
docs/            Arquitectura, decisiones, versiones y estado
```

## Desarrollo

Ver [`docs/desarrollo.md`](docs/desarrollo.md).

## Documentación

- [Arquitectura y convenciones](docs/arquitectura.md)
- [Versiones fijadas](docs/VERSIONS.md)
- [Estado de lo implementado](docs/estado.md)
- [Manual de uso](docs/manual-usuario.md)
- Alcance funcional y decisiones: documento "suite-municipal: alcance y arquitectura (etapa 1)" del proyecto.
