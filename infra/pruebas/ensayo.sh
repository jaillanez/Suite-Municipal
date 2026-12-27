#!/usr/bin/env bash
# Ensayo completo del entorno de PRUEBAS en una máquina descartable (GitHub Actions):
# simula la red y el Caddy de suite-tarjeta, corre instalar.sh y caddy-sitio.sh tal cual se
# usarán en el servidor, y recorre el login de punta a punta con un usuario de prueba.
# Uso: sudo -E bash infra/pruebas/ensayo.sh <etiqueta-de-imágenes-ya-construidas>
set -euo pipefail
ETIQUETA="${1:?etiqueta}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
HOST=pruebas-1908.69.10.53.235.nip.io
DEST=/opt/municipal-pruebas

# 1) "suite-tarjeta" de mentira: su red, su Caddyfile y su Caddy (con certificados locales).
docker network create --subnet 172.30.0.0/24 tarjeta_default
mkdir -p /opt/Suite-Tarjeta/infra /opt/Suite-Tarjeta/.deploy
printf '{\n\tlocal_certs\n\tadmin off\n}\n\nriva.ensayo.invalid {\n\trespond "tarjeta" 200\n}\n' > /opt/Suite-Tarjeta/infra/Caddyfile
docker run -d --name tarjeta-caddy-1 --network tarjeta_default --ip 172.30.0.10 \
  --label com.docker.compose.project=tarjeta --label com.docker.compose.service=caddy \
  -v /opt/Suite-Tarjeta/infra/Caddyfile:/etc/caddy/Caddyfile:ro caddy:2-alpine
# Señuelos con los nombres genéricos que tarjeta tiene en su red (db, web, api, keycloak,
# correo): si 1908 usara esos nombres, le hablaría a tarjeta y no arrancaría (el ensayo falla).
for n in db web api keycloak correo; do
  docker run -d --name "senuelo-$n" --network tarjeta_default --network-alias "$n" caddy:2-alpine \
    caddy respond --listen :5432 "senuelo" >/dev/null
done
sleep 3

# 2) Entorno de pruebas, con los mismos archivos que van al servidor.
mkdir -p "$DEST"
cp -r "$REPO"/infra/pruebas/. "$DEST"/
cd "$DEST"
bash caddy-sitio.sh agregar
sleep 5
mkdir -p ensayo-ca
docker cp tarjeta-caddy-1:/data/caddy/pki/authorities/local/root.crt ensayo-ca/ca.crt
chmod 644 ensayo-ca/ca.crt
SIN_PULL=1 COMPOSE_EXTRA="$DEST/compose.ensayo.yml" bash instalar.sh "$ETIQUETA" | tee /tmp/instalar.log
grep -q "Textos del ingreso actualizados" /tmp/instalar.log || { echo "FALLA textos del ingreso"; exit 1; }

# 3) Recorrido por HTTPS a través de Caddy, como un navegador.
# Va directo a la dirección de Caddy: el puerto 443 de la máquina a veces ya está ocupado.
CURL=(curl -sS --cacert ensayo-ca/ca.crt --resolve "$HOST:443:172.30.0.10" --resolve "comercio.rivadavia.gob.ar:443:172.30.0.10" -b /tmp/c -c /tmp/c)
B="https://$HOST"
codigo() { "${CURL[@]}" -o /dev/null -w '%{http_code}' "$1"; }
[[ "$(codigo "$B/")" == 200 ]] || { echo "FALLA portal"; exit 1; }
"${CURL[@]}" "$B/kc/realms/rivadavia/.well-known/openid-configuration" | grep -q "\"issuer\":\"$B/kc/realms/rivadavia\"" \
  || { echo "FALLA issuer"; exit 1; }
[[ "$(codigo "$B/kc/admin/")" == 404 ]] || { echo "FALLA consola admin expuesta"; exit 1; }
[[ "$(codigo "$B/kc/realms/master/")" == 404 ]] || { echo "FALLA realm master expuesto"; exit 1; }
# El portal del comercio se instala apagado: ni páginas ni registro de cuentas.
grep -q "Ingreso de los comercios: prendido=false" /tmp/instalar.log || { echo "FALLA cuentas de comercios"; exit 1; }
[[ "$(codigo "$B/mi-cuenta")" == 404 ]] || { echo "FALLA portal del comercio expuesto"; exit 1; }
# Con el realm prendido este pedido redirige (302); apagado, da error.
alta="$B/kc/realms/comercios/protocol/openid-connect/registrations?client_id=portal-comercio&response_type=code&scope=openid&redirect_uri=https%3A%2F%2Fcomercio.rivadavia.gob.ar%2Fmi-cuenta%2Fvolver"
cuentas="$(codigo "$alta")"
[[ "$cuentas" == 400 ]] || { echo "FALLA registro de comercios expuesto: $cuentas"; exit 1; }
[[ "$(codigo "$B/correo/")" == 401 ]] || { echo "FALLA bandeja sin clave"; exit 1; }
grep -q "^PRUEBAS_CLAVE_USUARIOS=" .env
CLAVE="$(grep '^PRUEBAS_CLAVE_USUARIOS=' .env | cut -d= -f2-)"
# Login con admin.prueba: portal -> Keycloak -> formulario -> callback -> inicio.
form="$("${CURL[@]}" -L "$B/auth/login")"
accion="$(printf '%s' "$form" | grep -o 'action="[^"]*"' | head -1 | sed 's/^action="//; s/"$//; s/&amp;/\&/g')"
[[ "$accion" == "$B/kc/"* ]] || { echo "FALLA formulario de login"; exit 1; }
final="$("${CURL[@]}" -L -o /tmp/inicio.html -w '%{url_effective} %{http_code}' \
  --data-urlencode username=admin.prueba --data-urlencode "password=$CLAVE" "$accion")"
echo "Después del login: $final"
[[ "$final" == "$B/inicio 200" || "$final" == "$B/ 200" ]] || { echo "FALLA login"; exit 1; }
[[ "$(codigo "$B/expedientes")" == 200 ]] || { echo "FALLA página privada"; exit 1; }
grep -qi "admin" /tmp/inicio.html || { echo "FALLA: no muestra al usuario"; exit 1; }
# Datos DEMO cargados.
docker compose --env-file .env -f compose.yml exec -T m1908-db psql -U postgres -d municipal -tAc \
  "select count(*) from proveedores.proveedor where cuit like '30999999%'" | grep -qx 3

# 4) Prender el portal del comercio, con el bloque de Caddy tal cual va en el sitio de Comercio.
export SIN_PULL=1 COMPOSE_EXTRA="$DEST/compose.ensayo.yml"
sql_kc() { docker compose --env-file .env -f compose.yml exec -T m1908-db psql -v ON_ERROR_STOP=1 -U postgres -d keycloak -tAc "$1"; }
S=https://comercio.rivadavia.gob.ar
printf '\n%s {\n\t@comercio path / /habilitacion*\n\thandle @comercio {\n\t\trespond "sitio" 200\n\t}\n%s\n\thandle {\n\t\trespond "Not Found" 404\n\t}\n}\n' \
  "${S#https://}" "$(cat caddy-mi-cuenta.txt)" >> /opt/Suite-Tarjeta/infra/Caddyfile
docker kill --signal=USR1 tarjeta-caddy-1 >/dev/null; sleep 5
[[ "$(codigo "$S/mi-cuenta")" == 404 ]] || { echo "FALLA: el portal se ve estando apagado"; exit 1; }
! bash portal-comercio.sh prender || { echo "FALLA: se prendió sin correo real"; exit 1; }
# Un correo de mentira, con signos que podrían romper el .env. No se manda nada.
sql_kc "delete from realm_smtp_config where realm_id = (select id from realm where name = 'rivadavia')" >/dev/null
sql_kc "insert into realm_smtp_config (realm_id, name, value) select r.id, v.n, v.v from realm r, (values ('host','smtp.ensayo.invalid'),('port','587'),('from','no-responder@ensayo.invalid'),('auth','true'),('starttls','true'),('user','ensayo'),('password','a\$b''c#d e')) v(n, v) where r.name = 'rivadavia'" >/dev/null
bash portal-comercio.sh correo
docker compose --env-file .env -f compose.yml -f compose.ensayo.yml exec -T m1908-api python -c '
from municipal.config import get_settings
c = get_settings()
assert (c.smtp_host, c.smtp_port, c.smtp_starttls, c.smtp_usuario) == ("smtp.ensayo.invalid", 587, True, "ensayo")
assert c.smtp_password.get_secret_value() == "a$b\x27c#d e"
assert c.correo_remitente == "Municipalidad de Rivadavia <no-responder@ensayo.invalid>"' \
  || { echo "FALLA correo real en la API"; exit 1; }
sql_kc "select count(*) from realm_smtp_config c join realm r on r.id = c.realm_id where r.name = 'comercios' and c.name = 'password' and c.value = 'a\$b''c#d e'" \
  | grep -qx 1 || { echo "FALLA correo real en las cuentas"; exit 1; }
bash portal-comercio.sh prender
bash portal-comercio.sh estado
[[ "$(codigo "$S/mi-cuenta")" == 200 && "$(codigo "$S/")" == 200 ]] || { echo "FALLA portal prendido"; exit 1; }
alta="$("${CURL[@]}" -L "$S/mi-cuenta/ingresar?crear")"
grep -q "Crear la cuenta de tu comercio" <<<"$alta" || { echo "FALLA registro de cuentas"; exit 1; }
for ruta in /kc/admin/ /kc/realms/master/ /kc/realms/rivadavia/ /expedientes; do
  [[ "$(codigo "$S$ruta")" == 404 ]] || { echo "FALLA: $ruta se ve en el sitio de Comercio"; exit 1; }
done
bash portal-comercio.sh apagar
[[ "$(codigo "$S/mi-cuenta")" == 404 ]] || { echo "FALLA: no se apagó"; exit 1; }
bash portal-comercio.sh correo-simulado
grep -q "Avisos de 1908: bandeja simulada" <<<"$(bash portal-comercio.sh estado)" || { echo "FALLA correo simulado"; exit 1; }

# 5) La copia diaria se hace y se puede leer.
bash respaldo-diario.sh
[[ "$(ls respaldos/diarios/*.dump | wc -l)" == 2 ]] || { echo "FALLA copia diaria"; exit 1; }

# Quitar el sitio deja el Caddyfile como estaba.
bash caddy-sitio.sh quitar
! grep -q "1908 · PRUEBAS" /opt/Suite-Tarjeta/infra/Caddyfile || { echo "FALLA: quedó el sitio en el Caddyfile"; exit 1; }
echo "ENSAYO OK"
