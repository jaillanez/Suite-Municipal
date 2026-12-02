# Arquitectura

## Decisiones

| Decisión | Motivo |
| --- | --- |
| Sistema separado de suite-tarjeta | Aislar la disponibilidad de tarjetas y del diario Riva+ |
| Monolito modular: una API, una base, un esquema por módulo | Volumen de un municipio; un solo despliegue; los módulos se pueden separar después |
| Mismo stack y versiones que suite-tarjeta | Portar presupuesto, flota y habilitaciones sin reescribirlos |
| Proveedor de identidad único (OIDC) para ambas suites | Un usuario y una baja para los dos sistemas. Keycloak, realm `rivadavia`, cliente `suite-municipal-web` |
| Mismo servidor que suite-tarjeta | Decisión del municipio; riesgo aceptado. Mitigación: contenedores con límites de CPU y memoria, bases separadas, despliegues independientes |
| Sin Redis ni colas por ahora | No hay un problema concreto que lo justifique |

## Módulos previstos

Base (identidad, roles, auditoría, configuración) → registro de proveedores → presupuesto → compras
y contrataciones → contabilidad → tesorería → flota y habilitaciones → migración desde suite-tarjeta.

## Capas

```
src/municipal/
  config.py                     configuración por variables de entorno
  main.py                       creación de la app y rutas de salud
  shared/domain/                reglas comunes sin dependencias: dinero, tiempo
  shared/infrastructure/        base de datos, tipos de columna, logs
  shared/api/                   errores uniformes
  modules/<modulo>/domain/      reglas del módulo, sin SQLAlchemy ni FastAPI
  modules/<modulo>/application/ casos de uso
  modules/<modulo>/infrastructure/ modelos y repositorios
  migrations/                   Alembic
```

## Auditoría

`auditoria.evento` registra usuario, instante, acción, entidad e identificador, más datos adicionales.
Es de solo agregado: el rol de la API solo tiene `SELECT` e `INSERT`, y un trigger rechaza `UPDATE`,
`DELETE` y `TRUNCATE` incluso para el dueño de la tabla. El evento se graba en la misma transacción
que la operación auditada.

## Base de datos

- Roles: `municipal_migrator` (DDL, Alembic) y `municipal_app` (API, sin DDL).
- Importes `NUMERIC(18, 2)`; instantes `timestamptz`.
- Identificadores UUID v7 generados en Python (ordenables por tiempo).

## Ingreso y permisos

- El login y la recuperación de contraseña los hace **Keycloak** (OIDC, código + PKCE). Ni la API ni
  el frontend ven contraseñas.
- El servidor de Next.js guarda los tokens en una cookie cifrada (A256GCM) y `httpOnly`; el
  navegador no puede leerlos. `src/proxy.ts` renueva el token antes de que venza. El ID token va en
  otra cookie (`/auth`), solo para cerrar la sesión de Keycloak sin pantalla de confirmación.
- La API valida cada token (firma con las claves públicas de Keycloak, emisor, audiencia
  `suite-municipal-api`, vencimiento) y toma los roles del cliente `suite-municipal-web`. Los roles de
  otras suites no dan acceso.
- Roles y permisos (`modules/identidad/domain/actor.py`): `usuario` → ingresar; `administrador` →
  ingresar y configurar; `registro_proveedores` → ingresar y revisar el registro de proveedores. La interfaz oculta lo que no corresponde, pero el control real es de la API.


## Registro de proveedores

- Esquema `proveedores`: `documento_requerido` y `rubro` (configurables), `proveedor` (un CUIT, una
  fila), `proveedor_rubro` y `archivo` (papeles en la base, `bytea`; al reemplazar uno, el anterior
  queda como no vigente). La app no tiene permiso de `DELETE` salvo en `proveedor_rubro`.
- El proveedor **no tiene cuenta** (decisión del municipio, 02/12/2026). Presenta un formulario
  público y sigue el trámite con un enlace personal: se guarda solo el hash SHA-256 del token, vence
  y se reemplaza con cada correo.
- Presentar un CUIT ya registrado no cambia nada y avisa al correo registrado; la respuesta es la
  misma, para no revelar qué CUIT están inscriptos.
- Los papeles se validan por contenido (PDF, JPG, PNG), tamaño y vencimiento. Viajan en base64 desde
  el servidor de Next para no sumar dependencias para `multipart`.
- Los correos se mandan después del commit; si fallan, el trámite queda igual y el error va al log
  (sin destinatario).
- Los estados y pasos son una propuesta de esta etapa, aceptada para avanzar; se ajustan cuando el
  municipio confirme su circuito.
