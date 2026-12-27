# Entorno de PRUEBAS de 1908 en el servidor

Para probar 1908 con un link real (https) desde la computadora o el celular: dictado, carga
de expedientes, recorridos. **No es producción**: datos DEMO ficticios, correo simulado (no
sale nada afuera), usuarios de prueba.

| Dato | Valor |
| --- | --- |
| Dirección | `https://pruebas-1908.69.10.53.235.nip.io` (nip.io apunta a la IP, sin tocar DNS del municipio) |
| Servidor | el de suite-tarjeta, `69.10.53.235` (4 CPU, 14 GB; medido 08/12/2026: ~10 GB libres) |
| Carpeta | `/opt/municipal-pruebas` (aparte de `/opt/Suite-Tarjeta`) |
| Contenedores | `municipal-pruebas-*`: base PostgreSQL 18.6, Keycloak 26.8.2, Mailpit, API, web. Con límite de memoria (en total 2,9 GB como máximo) |
| Bandeja de correo | `https://pruebas-1908.69.10.53.235.nip.io/correo/` (usuario y clave en el `.env` del servidor) |
| Usuarios | los de prueba del realm de desarrollo (`admin.prueba`, `mesa.prueba`, ...) con UNA clave al azar, en el `.env` del servidor |

## Qué toca de suite-tarjeta (y qué no)

- **No toca** su base, Redis, `.env`, imágenes, contenedores ni volúmenes.
- **Sí**: agrega un bloque de sitio (`infra/pruebas/caddy-sitio.txt`) al Caddyfile de tarjeta
  (`/opt/Suite-Tarjeta/infra/Caddyfile`) y le pide a Caddy que relea la configuración (señal
  USR1, sin reiniciar; si la configuración fuese inválida Caddy sigue con la anterior). Antes se
  valida y se guarda una copia en `/opt/municipal-pruebas/respaldos/`.
- **Sí**: el portal, Keycloak y la bandeja se conectan a la red `tarjeta_default` para que Caddy
  los alcance, con nombres propios (`m1908-*`). La base y la API de 1908 no.
- La consola de administración de Keycloak no se publica.
- Cuando suite-tarjeta publica una versión nueva, su despliegue reescribe el Caddyfile desde su
  repositorio y el sitio de 1908 desaparece (Riva+ no se afecta). Se vuelve a agregar con
  `bash caddy-sitio.sh agregar`. Para que quede fijo hay que sumar el bloque al repositorio de
  suite-tarjeta (pendiente de autorización).

## Instalar o actualizar

Las imágenes las construye y ensaya GitHub Actions (`.github/workflows/pruebas-servidor.yml`)
en cada PR, y las publica en `ghcr.io/jaillanez/suite-municipal-{api,web}` al mergear a `main`
(etiquetas: el commit y `pruebas`).

1. Copiar `infra/pruebas/` del repo a `/opt/municipal-pruebas/` en el servidor.
2. `cd /opt/municipal-pruebas && bash instalar.sh <commit-de-main>`: genera los secretos la
   primera vez (`.env`, permisos 600), baja imágenes, migra, carga datos DEMO y levanta todo.
3. Solo la primera vez (o después de una publicación de tarjeta): `bash caddy-sitio.sh agregar`.

Para ver las claves de prueba (solo en el servidor): `grep -E 'CLAVE_USUARIOS|CORREO_UI' .env`.

## Asistente de IA (clave del servicio)

La API toma la clave de `MUNICIPAL_IA_API_KEY` del `.env` de `/opt/municipal-pruebas/` (nunca del
repo). Para cargarla o cambiarla: agregar o editar en ese `.env` las líneas
`MUNICIPAL_IA_API_KEY=...` (y si hace falta `MUNICIPAL_IA_BASE_URL` y `MUNICIPAL_IA_MODELO`;
por defecto DeepSeek, `deepseek-chat`) y recrear solo la API:
`docker compose --env-file .env -f compose.yml up -d m1908-api`. La API usa la red `salida`
(propia de 1908) para llegar al servicio; la base sigue sin salida a Internet. Después, un
administrador enciende el asistente en **Configuración** (viene apagado).

## Correo de liquidaciones

La contraseña del correo se carga desde Tesorería → Configuración y se guarda cifrada con
`MUNICIPAL_CIFRADO_CLAVE`, que va solo en el `.env` de `/opt/municipal-pruebas/` (nunca en el
repo). Para crearla, una sola vez:
`echo "MUNICIPAL_CIFRADO_CLAVE=$(docker compose --env-file .env -f compose.yml exec -T m1908-api python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" >> .env`.
Si se pierde o se cambia, hay que volver a cargar la contraseña del correo. Para prender la lectura
diaria, agregar `MUNICIPAL_CORREO_LECTURA_PROGRAMADA=true`. En los dos casos, recrear solo la API:
`docker compose --env-file .env -f compose.yml up -d m1908-api`. La API sale a Internet por la red
`salida` (puerto 993 del servidor de correo).

## Portal del comercio

Queda instalado pero apagado: `/mi-cuenta` responde 404 y el realm `comercios` se importa desactivado, así nadie
puede crear una cuenta. Para prenderlo:

1. Copiar `compose.yml`, `instalar.sh`, `keycloak/` y `themes/` de `infra/pruebas` e instalar como siempre
   (`instalar.sh` genera `PORTAL_COMERCIO_CLIENT_SECRET` en el `.env`).
2. Correo real en Keycloak (realm `comercios`) y en la API: con la bandeja simulada, nadie puede confirmar su cuenta.
3. En el Caddy del sitio comercio.rivadavia.gob.ar (suite-tarjeta), antes del `handle` final:

   ```
   @mi_cuenta path /mi-cuenta /mi-cuenta/* /m1908/*
   handle @mi_cuenta {
       reverse_proxy m1908-portal:3000
   }
   @cuentas path /kc/realms/comercios/* /kc/resources/*
   handle @cuentas {
       reverse_proxy m1908-identidad:8080
   }
   ```

4. En el `.env`: `PORTAL_COMERCIO_ISSUER=https://comercio.rivadavia.gob.ar/kc/realms/comercios` y
   `MUNICIPAL_SITIO_COMERCIO_URL=https://comercio.rivadavia.gob.ar`; correr de nuevo `bash instalar.sh <commit>` con
   el mismo commit, que activa el realm y recrea la API y el portal.

Para apagarlo, vaciar `PORTAL_COMERCIO_ISSUER` y correr otra vez `instalar.sh`. Las cuentas y las
declaraciones quedan guardadas.

## Antenas (la primera vez)

El Keycloak del servidor importó el realm una sola vez: el rol nuevo no llega con la instalación.

1. Instalar como siempre. La migración crea el esquema `antenas` vacío.
2. En Keycloak, realm `rivadavia`, cliente `suite-municipal-web`: crear el rol `antenas`. Crear el usuario de la empresa con
   su correo verificado, **solo** con ese rol y sin contraseña: la crea con «¿Olvidaste tu contraseña?».
3. Antenas → Configuración: elegir la oficina del municipio y escribir el nombre de la empresa.
4. Tesorería → Configuración: marcar los rubros «Antenas» y «Construcción» en el concepto con el que se cobran. Sin
   eso la caja no puede cobrar la boleta.
5. Antenas → Cargar planilla, con el Excel de la empresa.
6. Para el mapa, `MAPA_IMAGENES_URL` en el `.env`. Sin eso no aparece el botón y el resto funciona igual.

Volver atrás: `bash instalar.sh <commit-anterior>`. Las tablas quedan y no molestan. Bajar la migración borra las antenas
cargadas: hacer antes una copia de la base.

## Volver atrás

- Sacar el link: `bash caddy-sitio.sh quitar` (deja el Caddyfile como antes; hay copias en `respaldos/`).
- Apagar 1908 de pruebas: `docker compose --env-file .env -f compose.yml down` (conserva los datos).
- Borrar todo, datos incluidos: `docker compose --env-file .env -f compose.yml down -v` y borrar
  `/opt/municipal-pruebas`.
- Volver a una versión anterior de 1908: `bash instalar.sh <commit-anterior>`.

## Ensayo automático

`infra/pruebas/ensayo.sh` (lo corre GitHub Actions) simula la red y el Caddy de tarjeta, usa
los mismos `instalar.sh` y `caddy-sitio.sh`, y comprueba: portal por https, emisor de Keycloak,
consola de Keycloak y realm master cerrados, bandeja con clave, login completo de
`admin.prueba`, una página privada, datos DEMO cargados y que `quitar` deja el Caddyfile limpio.
No prueba la salida a Internet real ni el certificado de Let's Encrypt: eso se verifica en el
servidor al instalar.

## Antes de producción (no aplica a pruebas)

Datos reales, Keycloak compartido con suite-tarjeta, correo real, backups y dominio propio
se definen aparte, con autorización.

## Subir informes de Rentas desde el servidor

Hace lo mismo que **Rentas → Contribuyentes → Informes subidos**, con los mismos controles, y se borra
desde esa pantalla. Son datos reales de vecinos: el Excel entra por la entrada estándar y no queda copia
en el servidor. Sin `--aplicar` solo dice qué trae.

```bash
docker compose exec -T m1908-api python -m municipal.modules.rentas.cargar_informe \
  --por "Nombre de quien lo pidió" --aplicar < informe.xls
```

La cuenta corriente no trae su fecha: se agrega `--fecha AAAA-MM-DD`.
