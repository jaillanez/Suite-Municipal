-- Roles de DESARROLLO. Las contraseñas de este archivo son solo para la base local.
-- En producción los roles se crean con contraseñas que se cargan como variables seguras.
--   municipal_migrator: dueño de los esquemas; lo usa Alembic.
--   municipal_app:      lo usa la API; sin permisos de DDL.
CREATE ROLE municipal_migrator LOGIN PASSWORD 'municipal_dev';
CREATE ROLE municipal_app LOGIN PASSWORD 'municipal_dev';
GRANT CONNECT, CREATE ON DATABASE municipal TO municipal_migrator;
GRANT CONNECT ON DATABASE municipal TO municipal_app;
-- Alembic guarda su tabla de versión en el esquema public.
GRANT USAGE, CREATE ON SCHEMA public TO municipal_migrator;
-- Lo que el migrador cree, la app lo puede leer y escribir salvo que la migración restrinja más.
ALTER DEFAULT PRIVILEGES FOR ROLE municipal_migrator
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO municipal_app;
ALTER DEFAULT PRIVILEGES FOR ROLE municipal_migrator
    GRANT USAGE, SELECT ON SEQUENCES TO municipal_app;
