#!/usr/bin/env bash
# Ensayo completo del entorno de PRUEBAS en una máquina descartable (GitHub Actions):
# simula la red y el Caddy de suite-tarjeta, corre instalar.sh y caddy-sitio.sh tal cual se
# usarán en el servidor, y recorre el ingreso de punta a punta con un usuario de prueba.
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
docker run -d --name tarjeta-caddy-1 --network tarjeta_default --ip 172.30.0.10 -p 443:443 \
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
SIN_PULL=1 COMPOSE_EXTRA="$DEST/compose.ensayo.yml" bash instalar.sh "$ETIQUETA"

# 3) Recorrido por HTTPS a través de Caddy, como un navegador.
CURL=(curl -sS --cacert ensayo-ca/ca.crt --resolve "$HOST:443:127.0.0.1" -b /tmp/c -c /tmp/c)
B="https://$HOST"
codigo() { "${CURL[@]}" -o /dev/null -w '%{http_code}' "$1"; }
[[ "$(codigo "$B/")" == 200 ]] || { echo "FALLA portal"; exit 1; }
[[ "$(codigo "$B/correo/")" == 401 ]] || { echo "FALLA bandeja sin clave"; exit 1; }
[[ "$(codigo "$B/ingresar")" == 200 ]] || { echo "FALLA pantalla de ingreso"; exit 1; }
# Sin sesión, una página privada manda a ingresar.
destino="$("${CURL[@]}" -o /dev/null -w '%{redirect_url}' "$B/expedientes")"
[[ "$destino" == "$B/ingresar?volver="* ]] || { echo "FALLA sin sesión: $destino"; exit 1; }
grep -q "^PRUEBAS_CLAVE_USUARIOS=" .env
grep -q "^PRUEBAS_RIVAPLUS_CLAVE_PRIVADA=" .env || { echo "FALLA credencial de Riva+"; exit 1; }
grep -q "TARJETA_GESTION1908_CLAVE_PUBLICA=" riva-publicos.txt || { echo "FALLA valores públicos"; exit 1; }
CLAVE="$(grep '^PRUEBAS_CLAVE_USUARIOS=' .env | cut -d= -f2-)"
# Ingreso con el administrador de prueba (DNI 99000001), como lo hace el portal, y sesión.
docker compose --env-file .env -f compose.yml exec -T -e CLAVE="$CLAVE" m1908-portal node -e '
  const api = "http://m1908-api:8000/api/v1/sesion";
  (async () => {
    const mala = await fetch(api + "/ingresar", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dni: "99000001", password: "otra" }) });
    if (mala.status !== 401) throw new Error("clave incorrecta: " + mala.status);
    const r = await fetch(api + "/ingresar", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dni: "99000001", password: process.env.CLAVE }) });
    if (r.status !== 200) throw new Error("ingreso: " + r.status);
    const t = await r.json();
    const s = await (await fetch(api, { headers: { Authorization: "Bearer " + t.acceso } })).json();
    if (!s.permisos.includes("configurar")) throw new Error("sin permisos de administrador");
    console.log("Ingreso OK:", s.nombre);
  })().catch((e) => { console.error("FALLA", e.message); process.exit(1); });'
# Datos DEMO cargados.
docker compose --env-file .env -f compose.yml exec -T m1908-db psql -U postgres -d municipal -tAc \
  "select count(*) from proveedores.proveedor where cuit like '30999999%'" | grep -qx 3
# Quitar el sitio deja el Caddyfile como estaba.
bash caddy-sitio.sh quitar
! grep -q "1908" /opt/Suite-Tarjeta/infra/Caddyfile
echo "ENSAYO OK"
