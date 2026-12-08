#!/bin/bash
# Roles del entorno de PRUEBAS. Corre una sola vez, con la base vacía.
# Las contraseñas llegan por variables (del .env del servidor); nunca se escriben acá.
#   municipal_migrator: dueño de los esquemas; lo usa Alembic.
#   municipal_app:      lo usa la API; sin permisos de DDL.
#   keycloak:           dueño de la base "keycloak" (login), separada de la de 1908.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -U postgres -d municipal \
  -v migrador="$PRUEBAS_MIGRATOR_PASSWORD" -v app="$PRUEBAS_APP_PASSWORD" -v kc="$PRUEBAS_KC_DB_PASSWORD" <<'SQL'
CREATE ROLE municipal_migrator LOGIN PASSWORD :'migrador';
CREATE ROLE municipal_app LOGIN PASSWORD :'app';
GRANT CONNECT, CREATE ON DATABASE municipal TO municipal_migrator;
GRANT CONNECT ON DATABASE municipal TO municipal_app;
GRANT USAGE, CREATE ON SCHEMA public TO municipal_migrator;
ALTER DEFAULT PRIVILEGES FOR ROLE municipal_migrator
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO municipal_app;
ALTER DEFAULT PRIVILEGES FOR ROLE municipal_migrator
    GRANT USAGE, SELECT ON SEQUENCES TO municipal_app;
CREATE ROLE keycloak LOGIN PASSWORD :'kc';
CREATE DATABASE keycloak OWNER keycloak;
SQL
