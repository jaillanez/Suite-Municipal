# suite-municipal

Sistema de gestión administrativa del municipio de Rivadavia (San Juan): presupuesto, contabilidad,
tesorería (órdenes de pago, bancos, caja y conciliación), compras y contrataciones, registro de
proveedores, habilitaciones comerciales y flota.

Es un sistema **separado de suite-tarjeta**, para no afectar la disponibilidad de la tarjeta de
beneficios ni del diario Riva+. Con suite-tarjeta solo se comparten los usuarios, a través de un
proveedor de identidad único (pendiente de implementar).

## Estado

**Etapa 1, base del proyecto.** Hay backend con salud, base de datos, migraciones y auditoría de solo
agregado. Todavía no hay módulos funcionales, login ni frontend. Detalle en
[`docs/estado.md`](docs/estado.md).

## Estructura

```
apps/api/        Backend FastAPI (Python 3.14, SQLAlchemy 2, Alembic)
infra/           Base de datos de desarrollo (Docker) y roles
docs/            Arquitectura, decisiones, versiones y estado
```

El frontend (Next.js, igual que suite-tarjeta) se agrega en la próxima etapa junto con el login.

## Desarrollo

Ver [`docs/desarrollo.md`](docs/desarrollo.md).

## Documentación

- [Arquitectura y convenciones](docs/arquitectura.md)
- [Versiones fijadas](docs/VERSIONS.md)
- [Estado de lo implementado](docs/estado.md)
- Alcance funcional y decisiones: documento "suite-municipal: alcance y arquitectura (etapa 1)" del proyecto.
