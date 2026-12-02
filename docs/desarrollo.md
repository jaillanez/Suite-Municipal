# Desarrollo local

## Requisitos

- [uv](https://docs.astral.sh/uv/) (instala Python 3.14 automáticamente).
- Docker, o un PostgreSQL local.

## Base de datos

```bash
docker compose -f infra/docker-compose.yml up -d
```

Levanta PostgreSQL 18.6 en el puerto **5433** (para no chocar con suite-tarjeta en 5432) y crea los
roles `municipal_migrator` (dueño del esquema, lo usa Alembic) y `municipal_app` (lo usa la API, sin
permisos de DDL). Las contraseñas de `infra/sql/00-roles.sql` son solo para desarrollo.

Sin Docker: crear la base `municipal` y ejecutar `infra/sql/00-roles.sql` como superusuario.

## Backend

```bash
cd apps/api
cp .env.example .env
uv sync --group dev
uv run alembic upgrade head
uv run uvicorn municipal.main:app --reload
```

- Salud: `GET http://localhost:8000/health` y `GET http://localhost:8000/health/db`.
- Documentación de la API: `http://localhost:8000/docs` (no se publica en producción).

## Pruebas y controles

```bash
cd apps/api
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy src
uv run pytest            # las pruebas de integración necesitan la base con las migraciones
```

## Variables de entorno

Todas llevan el prefijo `MUNICIPAL_`. Ver `apps/api/.env.example`.

| Variable | Para qué |
| --- | --- |
| `MUNICIPAL_ENVIRONMENT` | `dev`, `test`, `staging` o `prod`. En `prod` se oculta la documentación de la API |
| `MUNICIPAL_DEBUG` | Logs en nivel DEBUG |
| `MUNICIPAL_DATABASE_URL` | Conexión de la API (rol `municipal_app`) |
| `MUNICIPAL_DATABASE_MIGRATOR_URL` | Conexión de Alembic (rol `municipal_migrator`) |
| `MUNICIPAL_CORS_ORIGINS` | Orígenes del frontend permitidos, en formato JSON |
| `MUNICIPAL_MUNICIPIO_TIMEZONE` | Zona horaria del municipio |

## Migraciones

```bash
uv run alembic revision -m "descripcion"   # crear (escribir upgrade y downgrade a mano)
uv run alembic upgrade head                 # aplicar
uv run alembic downgrade -1                 # volver una atrás
```
