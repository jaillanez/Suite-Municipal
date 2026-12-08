#!/usr/bin/env bash
# Agrega o quita el sitio de PRUEBAS de 1908 en el Caddy de suite-tarjeta, SIN reiniciarlo.
#   bash caddy-sitio.sh agregar   |   bash caddy-sitio.sh quitar
# Mismo método que usa el despliegue de tarjeta (scripts/despliegue/continuo.py):
# 1) valida la configuración completa en el Caddy en marcha ANTES de tocar el archivo;
# 2) reescribe el archivo en el lugar (mismo inodo, el que Caddy tiene montado);
# 3) recarga con la señal USR1 (Caddy sigue atendiendo; si la config fuera mala, conserva la anterior).
# Antes de cambiar nada guarda una copia del Caddyfile en /opt/municipal-pruebas/respaldos/.
#
# OJO: la próxima publicación de suite-tarjeta reescribe su Caddyfile desde su repositorio y este
# sitio desaparece (Riva+ no se afecta). Volver a correr "agregar" después de cada publicación,
# o sumar el bloque al repositorio de tarjeta (requiere autorización).
set -euo pipefail
cd "$(dirname "$0")"
ACCION="${1:?agregar | quitar}"
ARCHIVO=/opt/Suite-Tarjeta/infra/Caddyfile
CADDY="$(docker ps -q --filter label=com.docker.compose.project=tarjeta --filter label=com.docker.compose.service=caddy)"
[[ -n "$CADDY" ]] || { echo "No encuentro el contenedor de Caddy de tarjeta"; exit 1; }
[[ "$(docker exec "$CADDY" cat /etc/caddy/Caddyfile)" == "$(cat "$ARCHIVO")" ]] || {
  echo "El archivo no coincide con el que ve Caddy. No toco nada."; exit 1; }
test ! -e /opt/Suite-Tarjeta/.deploy/transaction.json || {
  echo "Hay una publicación de tarjeta en curso. No toco nada."; exit 1; }

mkdir -p respaldos
cp -p "$ARCHIVO" "respaldos/Caddyfile.$(date +%Y%m%d-%H%M%S)"

actual="$(cat "$ARCHIVO")"
sin_sitio="$(printf '%s\n' "$actual" | python3 -c '
import sys,re
t=sys.stdin.read()
print(re.sub(r"\n# --- 1908 · entorno de PRUEBAS.*?# --- fin 1908 · PRUEBAS\n?", "\n", t, flags=re.S).rstrip("\n"))')"
# La dirección sale del .env (PRUEBAS_HOST); el bloque trae la de nip.io como molde.
HOST_SITIO="$(grep -E '^PRUEBAS_HOST=' .env 2>/dev/null | cut -d= -f2- || true)"
HOST_SITIO="${HOST_SITIO:-pruebas-1908.69.10.53.235.nip.io}"
[[ "$HOST_SITIO" =~ ^[a-z0-9.-]+$ ]] || { echo "PRUEBAS_HOST inválido"; exit 1; }
case "$ACCION" in
  agregar) nuevo="$sin_sitio
$(sed "s/^pruebas-1908\.69\.10\.53\.235\.nip\.io {/$HOST_SITIO {/" caddy-sitio.txt)" ;;
  quitar) nuevo="$sin_sitio" ;;
  *) echo "Acción inválida"; exit 1 ;;
esac

TMP="$(mktemp)"; trap 'rm -f "$TMP"' EXIT
printf '%s\n' "$nuevo" > "$TMP"
docker exec -i "$CADDY" caddy validate --config - --adapter caddyfile < "$TMP"
# Reescribir en el lugar (sin mv): Caddy tiene montado este mismo inodo.
python3 -c 'import os,sys;d=open(sys.argv[1]).read();f=open(sys.argv[2],"w");f.write(d);f.flush();os.fsync(f.fileno());f.close()' "$TMP" "$ARCHIVO"
[[ "$(docker exec "$CADDY" cat /etc/caddy/Caddyfile)" == "$(cat "$ARCHIVO")" ]] || {
  echo "Caddy no ve el archivo nuevo; restaurando la copia"
  cat "respaldos/$(ls -t respaldos | head -1)" > "$ARCHIVO"; exit 1; }
docker kill --signal=USR1 "$CADDY" >/dev/null
echo "Hecho ($ACCION). Copia anterior en $(pwd)/respaldos/"
