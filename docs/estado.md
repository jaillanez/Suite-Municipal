# Estado de lo implementado

Actualizado: 01/12/2026.

| Pieza | Estado |
| --- | --- |
| Backend FastAPI con configuración por entorno | Implementado |
| Salud de la API y de la base (`/health`, `/health/db`) | Implementado y probado |
| Errores uniformes en castellano, sin detalles técnicos al usuario | Implementado y probado |
| Logs JSON con redacción de contraseñas, tokens, CUIT, DNI y CBU | Implementado y probado |
| Importes en pesos con `Decimal` y formato `$ 1.234,56` | Implementado y probado |
| Fechas en hora de San Juan, formato dd/mm/aaaa | Implementado y probado |
| Auditoría de solo agregado (`auditoria.evento`) | Implementado y probado contra PostgreSQL |
| Migraciones Alembic con roles separados | Implementado; subida y bajada probadas |
| CI en GitHub Actions | Configurado |
| Login con proveedor de identidad (OIDC), usuarios y roles | Pendiente (próxima etapa) |
| Frontend Next.js: landing pública, área privada, menú, dashboard | Pendiente (próxima etapa) |
| Recuperación de contraseña | Pendiente; la resuelve el proveedor de identidad |
| Módulos funcionales | Pendientes, según el orden de etapas |
