# Versiones fijadas

Se alinean con suite-tarjeta (rama `produccion`, 29/11/2026). El lock exacto está en
`apps/api/uv.lock`.

| Componente | Versión | Nota |
| --- | --- | --- |
| Python | 3.14 (`~=3.14.6`) | suite-tarjeta usa 3.14.7; el entorno de pruebas de esta etapa solo tenía 3.14.6 disponible |
| PostgreSQL | 18.6 | Docker de desarrollo y CI |
| FastAPI | 0.141.1 | |
| uvicorn | 0.52.4 | |
| SQLAlchemy | 2.0.52 | |
| psycopg | 3.3.5 | |
| Pydantic | 2.13.5 | |
| pydantic-settings | 2.15.0 | |
| Alembic | 1.19.1 | |
| httpx | 0.28.1 | |
| ruff / mypy / pytest | 0.16.5 / 2.3.1 / 9.1.1 | desarrollo |
| Next.js / React / TypeScript | 16.3.4 / 19.2.8 / 5.9.3 | se incorporan con el frontend |
