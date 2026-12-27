#!/usr/bin/env bash
# Portal del comercio (/mi-cuenta). Correr como root en /opt/municipal-pruebas.
#
#   bash portal-comercio.sh estado            Dice si está prendido y por dónde salen los correos.
#   bash portal-comercio.sh correo            Correo real para los avisos de 1908 y las cuentas de los
#                                             comercios: la misma casilla que ya usa Keycloak para
#                                             recuperar la contraseña. No manda nada.
#   bash portal-comercio.sh correo-simulado   Vuelve a la bandeja simulada.
#   bash portal-comercio.sh probar <correo>   Manda UN correo de prueba a esa dirección.
#   bash portal-comercio.sh prender           Abre /mi-cuenta y el registro de cuentas.
#   bash portal-comercio.sh apagar            Los cierra. Las cuentas y declaraciones quedan guardadas.
#
# La contraseña del correo no se muestra: pasa de la base de Keycloak al .env, que solo lee root.
# Desde afuera, el portal se ve recién cuando el Caddy del sitio tiene el bloque caddy-mi-cuenta.txt.
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(pwd)" == /opt/municipal-pruebas ]] || { echo "Correr desde /opt/municipal-pruebas"; exit 1; }
[[ -f .env ]] || { echo "Falta .env: 1908 no está instalado acá"; exit 1; }
umask 077
SITIO=https://comercio.rivadavia.gob.ar
C=(docker compose --env-file .env -f compose.yml)
[[ -n "${COMPOSE_EXTRA:-}" ]] && C+=(-f "$COMPOSE_EXTRA")

guardar_env() { mkdir -p respaldos; cp -p .env "respaldos/env-antes-portal-$(date +%Y%m%d-%H%M%S)"; }
sacar() { local k; for k in "$@"; do sed -i "/^$k=/d" .env; done; }
smtp() { # smtp <realm>: su configuración de correo, en JSON
  "${C[@]}" exec -T m1908-db psql -U postgres -d keycloak -tAc \
    "select coalesce(json_object_agg(c.name, c.value), '{}') from realm_smtp_config c join realm r on r.id = c.realm_id where r.name = '$1'"
}
cuentas_smtp() { # lee {"smtpServer": …} y lo carga en el realm de los comercios
  "${C[@]}" exec -T -e KC_OPTS=-Xmx96m m1908-identidad bash -c '
    export KC_CLI_PASSWORD="$KC_BOOTSTRAP_ADMIN_PASSWORD"
    kc() { /opt/keycloak/bin/kcadm.sh "$@" --config /tmp/kcadm.config; }
    kc config credentials --server http://localhost:8080/kc --realm master --user admin </dev/null \
      && kc update realms/comercios -f -; r=$?; rm -f /tmp/kcadm.config; exit $r'
}
instalado() { sed -n 's/^IMAGE_TAG=//p' .env; }
host_de() { python3 -c 'import json,sys; print(json.load(sys.stdin).get("host",""))'; }

case "${1:-}" in
  estado)
    grep -q '^PORTAL_COMERCIO_ISSUER=.' .env && echo "Portal: prendido" || echo "Portal: apagado"
    echo "Avisos de 1908: $(sed -n "s/^CORREO_SMTP_HOST='\(.*\)'/\1/p" .env | grep . || echo 'bandeja simulada')"
    echo "Correos de las cuentas: $(smtp comercios | host_de)"
    ;;
  correo)
    datos="$(smtp rivadavia)"
    host="$(printf '%s' "$datos" | host_de)"
    [[ -n "$host" && "$host" != m1908-correo ]] || { echo "Keycloak no tiene un correo real cargado. No cambio nada."; exit 1; }
    renglones="$(printf '%s' "$datos" | python3 -c '
import json, sys
d = json.load(sys.stdin)
faltan = [k for k in ("host", "port", "from", "user", "password") if not d.get(k)]
if faltan or d.get("starttls") != "true":
    sys.exit("Falta en el correo de Keycloak: " + (", ".join(faltan) or "STARTTLS"))
valores = {
    "CORREO_REMITENTE": "Municipalidad de Rivadavia <" + d["from"] + ">",
    "CORREO_SMTP_HOST": d["host"],
    "CORREO_SMTP_PORT": d["port"],
    "CORREO_SMTP_STARTTLS": "true",
    "CORREO_SMTP_USUARIO": d["user"],
    "CORREO_SMTP_CLAVE": d["password"],
}
for k, v in valores.items():
    # Entre comillas simples docker compose lo toma tal cual, sin reemplazar «$».
    print(k + "=\x27" + v.replace("\x27", "\\\x27") + "\x27")
')"
    guardar_env
    sacar CORREO_REMITENTE 'CORREO_SMTP_[A-Z]*'
    printf '%s\n' "$renglones" >> .env
    printf '%s' "$datos" | python3 -c '
import json, sys
d = json.load(sys.stdin)
d["fromDisplayName"] = "Rivadavia Conecta"
print(json.dumps({"smtpServer": d}))' | cuentas_smtp
    "${C[@]}" up -d m1908-api
    echo "Correo real cargado: $host. No se mandó nada."
    ;;
  correo-simulado)
    guardar_env
    sacar CORREO_REMITENTE 'CORREO_SMTP_[A-Z]*'
    python3 -c 'import json; print(json.dumps({"smtpServer": json.load(open("keycloak/realm-comercios.json"))["smtpServer"]}))' | cuentas_smtp
    "${C[@]}" up -d m1908-api
    echo "Los correos vuelven a la bandeja simulada."
    ;;
  probar)
    [[ "${2:-}" == *@* ]] || { echo "Falta a qué correo mandar la prueba"; exit 1; }
    DESTINO="$2" "${C[@]}" exec -T -e DESTINO m1908-api python -c '
import os
from municipal.shared.infrastructure.correo import Mensaje, get_correo
ok = get_correo().enviar(Mensaje(os.environ["DESTINO"], "Prueba de correo de 1908",
    "Es una prueba del correo del portal del comercio de Rivadavia. No hay que responder.\n"))
print("El servidor de correo la aceptó." if ok else "No salió: ver el registro de la API.")
raise SystemExit(not ok)'
    ;;
  prender | apagar)
    if [[ "$1" == prender ]] && ! grep -q '^CORREO_SMTP_HOST=.' .env; then
      echo "Falta el correo real: sin él nadie puede confirmar su cuenta. Correr antes «correo»."; exit 1
    fi
    guardar_env
    sacar PORTAL_COMERCIO_ISSUER MUNICIPAL_SITIO_COMERCIO_URL
    if [[ "$1" == prender ]]; then
      printf '%s\n' "PORTAL_COMERCIO_ISSUER=$SITIO/kc/realms/comercios" "MUNICIPAL_SITIO_COMERCIO_URL=$SITIO" >> .env
    fi
    bash instalar.sh "$(instalado)"
    ;;
  *) sed -n '2,14p' "$0"; exit 1 ;;
esac
