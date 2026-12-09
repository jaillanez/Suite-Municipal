# Entorno de PRUEBAS de 1908 en el servidor

Para probar 1908 con un link real (https) desde la computadora o el celular: dictado, carga
de expedientes, recorridos. **No es producción**: datos DEMO ficticios, correo simulado (no
sale nada afuera), usuarios de prueba.

| Dato | Valor |
| --- | --- |
| Dirección | `https://pruebas-1908.69.10.53.235.nip.io` (nip.io apunta a la IP, sin tocar DNS del municipio) |
| Servidor | el de suite-tarjeta, `69.10.53.235` (4 CPU, 14 GB; medido 08/12/2026: ~10 GB libres) |
| Carpeta | `/opt/municipal-pruebas` (aparte de `/opt/Suite-Tarjeta`) |
| Contenedores | `municipal-pruebas-*`: base PostgreSQL 18.6, Mailpit, API, web. Con límite de memoria. (Keycloak se quitó el 09/12/2026: el ingreso es con Riva+) |
| Bandeja de correo | `https://pruebas-1908.69.10.53.235.nip.io/correo/` (usuario y clave en el `.env` del servidor) |
| Usuarios | **personas reales**: DNI y contraseña de Riva+, con roles asignados en Configuración → Usuarios (o fijos por `PRUEBAS_ADMINISTRADORES_DNI`). Además, los usuarios de prueba (DNI `99000001` a `99000009`) con UNA clave al azar, en el `.env` del servidor |

## Qué toca de suite-tarjeta (y qué no)

- **No toca** su base, Redis, `.env`, imágenes, contenedores ni volúmenes.
- **Sí**: agrega un bloque de sitio (`infra/pruebas/caddy-sitio.txt`) al Caddyfile de tarjeta
  (`/opt/Suite-Tarjeta/infra/Caddyfile`) y le pide a Caddy que relea la configuración (señal
  USR1, sin reiniciar; si la configuración fuese inválida Caddy sigue con la anterior). Antes se
  valida y se guarda una copia en `/opt/municipal-pruebas/respaldos/`.
- **Sí**: el portal y la bandeja se conectan a la red `tarjeta_default` para que Caddy los
  alcance, con nombres propios (`m1908-*`). La API también, solo para salir a Internet. La base no.
- **Sí (lectura)**: la API le pregunta a Riva+ (`https://rivaplus.rivadavia.gob.ar/api/integracion/v1/gestion/verificar-credencial`)
  si un DNI y una contraseña son correctos. Ese endpoint lo agrega el agente de suite-tarjeta
  (instrucciones fuera del repo); mientras no exista, las personas reales ven "No pudimos
  comprobar tus datos con Riva+" y los usuarios de prueba siguen funcionando.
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

### Conexión con Riva+ (una sola vez)

`instalar.sh` genera la credencial la primera vez (`PRUEBAS_RIVAPLUS_API_KEY` y
`PRUEBAS_RIVAPLUS_CLAVE_PRIVADA` en `.env`; no salen del servidor) y deja los dos valores
**públicos** para Riva+ en `riva-publicos.txt` (`TARJETA_GESTION1908_CLAVE_HASH` y
`TARJETA_GESTION1908_CLAVE_PUBLICA`). Esos valores se pasan al agente de suite-tarjeta. Cuando Riva+
publique el endpoint, comprobar desde el servidor:

```bash
docker compose --env-file .env -f compose.yml exec m1908-api python -m municipal.modules.identidad.rivaplus probar
```

Administradores fijos (por ejemplo, la primera persona que asigna roles): agregar en `.env`
`PRUEBAS_ADMINISTRADORES_DNI=["20123456"]` y volver a correr `bash instalar.sh <commit>`.

## Volver atrás

- Sacar el link: `bash caddy-sitio.sh quitar` (deja el Caddyfile como antes; hay copias en `respaldos/`).
- Apagar 1908 de pruebas: `docker compose --env-file .env -f compose.yml down` (conserva los datos).
- Borrar todo, datos incluidos: `docker compose --env-file .env -f compose.yml down -v` y borrar
  `/opt/municipal-pruebas`.
- Volver a una versión anterior de 1908: `bash instalar.sh <commit-anterior>`.

## Ensayo automático

`infra/pruebas/ensayo.sh` (lo corre GitHub Actions) simula la red y el Caddy de tarjeta, usa
los mismos `instalar.sh` y `caddy-sitio.sh`, y comprueba: portal por https, bandeja con clave,
pantalla de ingreso, que una página privada sin sesión manda a ingresar, la credencial para Riva+
generada, ingreso del administrador de prueba (y rechazo de una clave incorrecta), datos DEMO cargados y que `quitar` deja el Caddyfile limpio.
No prueba la salida a Internet real ni el certificado de Let's Encrypt: eso se verifica en el
servidor al instalar.

## Antes de producción (no aplica a pruebas)

Datos reales, correo real, backups y dominio propio
se definen aparte, con autorización.
