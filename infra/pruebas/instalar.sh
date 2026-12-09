#!/usr/bin/env bash
# Instala o actualiza el entorno de PRUEBAS de 1908 en el servidor (datos DEMO, no producción).
# Correr como root en /opt/municipal-pruebas:   bash instalar.sh <etiqueta-de-imagen>
# La etiqueta es el commit de main cuyas imágenes publicó GitHub Actions (o "pruebas").
#
# No toca nada de suite-tarjeta: ni su base, ni su .env, ni su Caddy. El sitio en Caddy se
# agrega aparte con caddy-sitio.sh (y se quita con caddy-sitio.sh quitar).
set -euo pipefail
cd "$(dirname "$0")"
ETIQUETA="${1:?Indicar la etiqueta de las imágenes (commit de main)}"
[[ "$ETIQUETA" =~ ^[a-z0-9._-]+$ ]] || { echo "Etiqueta inválida"; exit 1; }
[[ "$(pwd)" == /opt/municipal-pruebas ]] || { echo "Correr desde /opt/municipal-pruebas"; exit 1; }
docker network inspect tarjeta_default >/dev/null || { echo "No existe la red de tarjeta"; exit 1; }

azar() { python3 -c "import secrets;print(secrets.token_urlsafe($1))"; }

# 1) Secretos: se generan UNA vez, quedan solo en este servidor (.env con permisos 600).
if [[ ! -f .env ]]; then
  umask 077
  CLAVE_CORREO="$(azar 12)"
  cat > .env <<ENV
PRUEBAS_HOST=pruebas-1908.69.10.53.235.nip.io
REGISTRY=ghcr.io/jaillanez
IMAGE_TAG=$ETIQUETA
PRUEBAS_DB_PASSWORD=$(azar 24)
PRUEBAS_MIGRATOR_PASSWORD=$(azar 24)
PRUEBAS_APP_PASSWORD=$(azar 24)
PRUEBAS_SESSION_SECRET=$(azar 48)
PRUEBAS_CLAVE_USUARIOS=Prueba-$(azar 9)
PRUEBAS_CORREO_UI_AUTH=pruebas:$CLAVE_CORREO
ENV
  chmod 600 .env
  echo "Secretos generados en /opt/municipal-pruebas/.env (no se muestran)."
else
  sed -i "s/^IMAGE_TAG=.*/IMAGE_TAG=$ETIQUETA/" .env
fi
# Secretos que se agregaron después de la primera instalación (no se pisan si ya están).
grep -q '^PRUEBAS_API_SESION_SECRETO=' .env || echo "PRUEBAS_API_SESION_SECRETO=$(azar 48)" >> .env

# Credencial para preguntarle a Riva+ por el DNI y la contraseña: se genera UNA vez, acá. La
# clave privada no sale del servidor; a Riva+ solo se le pasan los dos valores PÚBLICOS.
if ! grep -q '^PRUEBAS_RIVAPLUS_CLAVE_PRIVADA=' .env; then
  docker run --rm --entrypoint python "$(grep '^REGISTRY=' .env | cut -d= -f2)/suite-municipal-api:$ETIQUETA" \
    -m municipal.modules.identidad.rivaplus generar 2>riva-publicos.txt \
    | sed 's/^MUNICIPAL_RIVAPLUS_/PRUEBAS_RIVAPLUS_/' >> .env
  echo "Generada la credencial para Riva+. Valores PÚBLICOS para Riva+ en $(pwd)/riva-publicos.txt"
fi

C=(docker compose --env-file .env -f compose.yml)
# Solo para el ensayo automático (GitHub Actions): agrega un archivo y usa imágenes locales.
[[ -n "${COMPOSE_EXTRA:-}" ]] && C+=(-f "$COMPOSE_EXTRA")

[[ -n "${SIN_PULL:-}" ]] || "${C[@]}" pull

# 2) Servicios base.
"${C[@]}" up -d --remove-orphans m1908-db m1908-correo
for _ in $(seq 1 30); do
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$("${C[@]}" ps -q m1908-db)")" == healthy ]] && break
  sleep 2
done

# 3) Migraciones con el rol migrador, en un contenedor que se borra al terminar.
"${C[@]}" run --rm --no-deps m1908-api alembic upgrade head

# 4) Datos DEMO ficticios (se puede repetir: no duplica nada).
"${C[@]}" exec -T m1908-db psql -v ON_ERROR_STOP=1 -U postgres -d municipal < datos-demo.sql

# 4b) Usuarios de PRUEBA (DNI 99000001 a 99000009), todos con la clave PRUEBAS_CLAVE_USUARIOS.
"${C[@]}" run --rm --no-deps -e "PRUEBAS_CLAVE_USUARIOS=$(grep '^PRUEBAS_CLAVE_USUARIOS=' .env | cut -d= -f2-)" \
  m1908-api python -m municipal.modules.identidad.usuarios_prueba --clave-env PRUEBAS_CLAVE_USUARIOS

# 5) API y portal (--remove-orphans saca el Keycloak de versiones anteriores).
"${C[@]}" up -d --remove-orphans
echo "Esperando que todo quede sano..."
for _ in $(seq 1 90); do
  web="$(docker inspect -f '{{.State.Health.Status}}' "$("${C[@]}" ps -q m1908-portal)" 2>/dev/null || true)"
  [[ "$web" == healthy ]] && break
  sleep 5
done
"${C[@]}" ps
[[ "$web" == healthy ]] || { echo "El portal no quedó sano: revisar '${C[*]} logs m1908-portal m1908-api'"; exit 1; }
echo "Listo. Falta (una sola vez) agregar el sitio en Caddy: bash caddy-sitio.sh agregar"
