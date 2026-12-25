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
PRUEBAS_KC_DB_PASSWORD=$(azar 24)
PRUEBAS_KC_ADMIN_PASSWORD=$(azar 24)
PRUEBAS_OIDC_CLIENT_SECRET=$(azar 32)
PRUEBAS_SESSION_SECRET=$(azar 48)
PRUEBAS_CLAVE_USUARIOS=Prueba-$(azar 9)
PRUEBAS_CORREO_UI_AUTH=pruebas:$CLAVE_CORREO
ENV
  chmod 600 .env
  echo "Secretos generados en /opt/municipal-pruebas/.env (no se muestran)."
else
  sed -i "s/^IMAGE_TAG=.*/IMAGE_TAG=$ETIQUETA/" .env
fi

# Secreto del portal del comercio: se agrega una vez a los .env que ya existían.
grep -q '^PORTAL_COMERCIO_CLIENT_SECRET=' .env || echo "PORTAL_COMERCIO_CLIENT_SECRET=$(azar 32)" >> .env

C=(docker compose --env-file .env -f compose.yml)
# Solo para el ensayo automático (GitHub Actions): agrega un archivo y usa imágenes locales.
[[ -n "${COMPOSE_EXTRA:-}" ]] && C+=(-f "$COMPOSE_EXTRA")

# 2) Imágenes y servicios base.
[[ -n "${SIN_PULL:-}" ]] || "${C[@]}" pull
"${C[@]}" up -d --remove-orphans m1908-db m1908-correo
for _ in $(seq 1 30); do
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$("${C[@]}" ps -q m1908-db)")" == healthy ]] && break
  sleep 2
done

# 3) Migraciones con el rol migrador, en un contenedor que se borra al terminar.
"${C[@]}" run --rm --no-deps m1908-api alembic upgrade head

# 4) Datos DEMO ficticios (se puede repetir: no duplica nada).
"${C[@]}" exec -T m1908-db psql -v ON_ERROR_STOP=1 -U postgres -d municipal < datos-demo.sql

# 5) Login, API y portal.
"${C[@]}" up -d --remove-orphans
echo "Esperando que todo quede sano..."
for _ in $(seq 1 90); do
  web="$(docker inspect -f '{{.State.Health.Status}}' "$("${C[@]}" ps -q m1908-portal)" 2>/dev/null || true)"
  [[ "$web" == healthy ]] && break
  sleep 5
done
# Keycloak puede decir "listo" mientras todavía importa el realm: esperar a que lo publique.
for _ in $(seq 1 60); do
  "${C[@]}" exec -T m1908-identidad bash -c 'exec 3<>/dev/tcp/127.0.0.1/8080 && printf "GET /kc/realms/rivadavia/.well-known/openid-configuration HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n" >&3 && head -1 <&3' 2>/dev/null | grep -q " 200" && { kc=ok; break; }
  sleep 5
done
"${C[@]}" ps
[[ "${kc:-}" == ok ]] || { echo "Keycloak no publicó el realm: revisar '${C[*]} logs m1908-identidad'"; exit 1; }
[[ "$web" == healthy ]] || { echo "El portal no quedó sano: revisar '${C[*]} logs m1908-portal m1908-api m1908-identidad'"; exit 1; }

# 6) Textos del ingreso y de los correos en castellano. Keycloak importa el realm una sola vez: si
#    ya existía, los textos nuevos se cargan acá (se puede repetir). No toca usuarios ni claves.
python3 -c 'import json;print(json.dumps(json.load(open("keycloak/realm-pruebas.json"))["localizationTexts"]["es"]))' \
  | "${C[@]}" exec -T -e KC_OPTS=-Xmx96m m1908-identidad bash -c '
      export KC_CLI_PASSWORD="$KC_BOOTSTRAP_ADMIN_PASSWORD"
      kc() { /opt/keycloak/bin/kcadm.sh "$@" --config /tmp/kcadm.config; }
      kc config credentials --server http://localhost:8080/kc --realm master --user admin </dev/null \
        && kc create realms/rivadavia/localization/es -f -; r=$?; rm -f /tmp/kcadm.config; exit $r' \
  && echo "Textos del ingreso actualizados." \
  || echo "AVISO: no se pudieron actualizar los textos del ingreso (el sistema funciona igual)."

# 7) Cuentas de los comercios: prendidas solo si el portal lo está. Apagadas, nadie puede registrarse.
cuentas=false
grep -q '^PORTAL_COMERCIO_ISSUER=.' .env && cuentas=true
"${C[@]}" exec -T -e KC_OPTS=-Xmx96m -e CUENTAS="$cuentas" m1908-identidad bash -c '
    export KC_CLI_PASSWORD="$KC_BOOTSTRAP_ADMIN_PASSWORD"
    kc() { /opt/keycloak/bin/kcadm.sh "$@" --config /tmp/kcadm.config; }
    kc config credentials --server http://localhost:8080/kc --realm master --user admin </dev/null \
      && kc update realms/comercios -s enabled="$CUENTAS"; r=$?; rm -f /tmp/kcadm.config; exit $r' \
  || { echo "No se pudo dejar el ingreso de los comercios en prendido=$cuentas: revisar Keycloak"; exit 1; }
echo "Ingreso de los comercios: prendido=$cuentas."
echo "Listo. Falta (una sola vez) agregar el sitio en Caddy: bash caddy-sitio.sh agregar"
