#!/usr/bin/env bash
# Pase de Comercio desde Riva+ (suite-tarjeta) a 1908. Correr como root en /opt/municipal-pruebas.
#
#   bash pase-comercio.sh preparar   Copia de seguridad de las dos bases y de los archivos, y una
#                                    copia aislada de Riva+ (contenedor m1908-pase) para leer de ahí.
#   bash pase-comercio.sh prueba     Pase completo, dos veces, sobre una COPIA de la base de 1908.
#                                    Con --sin-decretos deja en Riva+ las habilitaciones que tienen
#                                    decreto, con su solicitud. «ensayo» y «aplicar» usan lo mismo.
#   bash pase-comercio.sh ensayo     Sobre la base de 1908, sin guardar nada.
#   bash pase-comercio.sh aplicar    Pase real. Solo si «prueba» y «ensayo» dieron bien hoy con esa
#                                    misma copia. Necesita autorización de Jorgeilla.
#   bash pase-comercio.sh quitar-ejemplos            Copia de la base de 1908, saca los datos de
#                                    ejemplo sobre esa copia y después cuenta sobre 1908 sin guardar.
#   bash pase-comercio.sh quitar-ejemplos --autorizado   Lo mismo y, si dio igual, los saca de 1908.
#   bash pase-comercio.sh unificar [--autorizado] SOL-… SOL-…   Une solicitudes repetidas del mismo
#                                    titular: copia de la base, prueba sobre esa copia, prueba sobre
#                                    1908 sin guardar y, con --autorizado, lo guarda.
#   bash pase-comercio.sh limpiar    Borra la copia aislada (las copias de seguridad quedan).
#
# En Riva+ solo se lee: pg_dump de su base y los archivos en solo lectura. No manda correos.
# Si después del pase entran más solicitudes en Riva+, se repite todo desde «preparar»: lo ya
# copiado se saltea y entra solo lo nuevo.
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(pwd)" == /opt/municipal-pruebas ]] || { echo "Correr desde /opt/municipal-pruebas"; exit 1; }
[[ -f .env ]] || { echo "Falta .env: 1908 no está instalado acá"; exit 1; }
umask 077

TRABAJO=/opt/municipal-pruebas/pase-comercio
COPIA=m1908-pase
ORIGEN_DB="${ORIGEN_DB:-$(docker ps -q -f label=com.docker.compose.project=tarjeta -f label=com.docker.compose.service=db | head -1)}"
ORIGEN_VOLUMEN="${ORIGEN_VOLUMEN:-tarjeta_contenido}"
ENLACE_DIAS="${ENLACE_DIAS:-365}"
C=(docker compose --env-file .env -f compose.yml)
db() { "${C[@]}" exec -T m1908-db "$@"; }
copia() { docker exec -i "$COPIA" "$@"; }

correr() { # correr <nombre del informe> [opciones del pase]
  local nombre="$1"; shift
  [[ -f "$TRABAJO/sello" ]] || { echo "Falta correr «preparar»"; exit 1; }
  # Las direcciones van por variables de entorno: no quedan a la vista en la lista de procesos.
  PASE_ORIGEN_URL="postgresql://lector_pase:$(cat "$TRABAJO/clave")@$COPIA:5432/tarjeta" \
    "${C[@]}" run --rm --no-deps -T -e PASE_ORIGEN_URL ${DESTINO_COPIA:+-e MUNICIPAL_DATABASE_MIGRATOR_URL} \
    -v "$TRABAJO/contenido:/pase/contenido:ro" -v "$TRABAJO/informes:/pase/informes" \
    m1908-api python -m municipal.pase habilitaciones --archivos /pase/contenido \
    --informe "/pase/informes/$nombre" --enlace-dias "$ENLACE_DIAS" \
    $([[ -f "$TRABAJO/sin-decretos" ]] && echo --sin-decretos) "$@"
}

copiar_1908() { # copiar_1908 <copia de seguridad>: la levanta como pase_prueba y apunta ahí
  local clave; clave="$(sed -n 's/^PRUEBAS_MIGRATOR_PASSWORD=//p' .env)"
  db psql -q -U postgres -d postgres -c 'DROP DATABASE IF EXISTS pase_prueba WITH (FORCE)'
  db createdb -U postgres --template=template0 pase_prueba
  trap 'db psql -q -U postgres -d postgres -c "DROP DATABASE IF EXISTS pase_prueba WITH (FORCE)"' EXIT
  db pg_restore -U postgres --exit-on-error -d pase_prueba < "$1"
  export MUNICIPAL_DATABASE_MIGRATOR_URL="postgresql+psycopg://municipal_migrator:$clave@m1908-db:5432/pase_prueba"
}

quitar() { "${C[@]}" run --rm --no-deps -T "$@"; } # quitar [opciones de docker] m1908-api ...

case "${1:-}" in
quitar-ejemplos)
  case "${2:-}" in "" | --autorizado) ;; *) echo "Opción desconocida: $2"; exit 1 ;; esac
  sello="$(date -u +%Y%m%d-%H%M%S)"
  mkdir -p respaldos
  respaldo="respaldos/municipal-antes-quitar-ejemplos-$sello.dump"
  db pg_dump -U postgres -Fc municipal > "$respaldo"
  copiar_1908 "$respaldo"
  orden=(m1908-api python -m municipal.pase quitar-ejemplos)
  echo "Sobre una copia:"
  en_copia="$(quitar -e MUNICIPAL_DATABASE_MIGRATOR_URL "${orden[@]}" --aplicar)"
  echo "${en_copia/GUARDADO en 1908./Guardado en la copia.}"
  unset MUNICIPAL_DATABASE_MIGRATOR_URL
  echo "Sobre 1908, sin guardar:"
  en_1908="$(quitar "${orden[@]}")"
  echo "$en_1908"
  [[ "$(grep '":' <<<"$en_copia")" == "$(grep '":' <<<"$en_1908")" ]] || { echo "ERROR: no dio lo mismo"; exit 1; }
  if [[ "${2:-}" == --autorizado ]]; then
    echo "Sobre 1908, guardando:"
    quitar "${orden[@]}" --aplicar
  fi
  ls -l "$respaldo"
  ;;
unificar)
  shift
  guardar=""
  [[ "${1:-}" == --autorizado ]] && { guardar=si; shift; }
  (($# >= 2)) || { echo "Faltan los códigos: al menos dos"; exit 1; }
  sello="$(date -u +%Y%m%d-%H%M%S)"
  mkdir -p respaldos
  respaldo="respaldos/municipal-antes-unificar-$sello.dump"
  db pg_dump -U postgres -Fc municipal > "$respaldo"
  copiar_1908 "$respaldo"
  # El programa usa la conexión de la API: en la copia se le pasa la otra dirección.
  export MUNICIPAL_DATABASE_URL="$MUNICIPAL_DATABASE_MIGRATOR_URL"
  orden=(m1908-api python -m municipal.modules.habilitaciones.unificar_codigos --por "A pedido de Jorgeilla")
  echo "Sobre una copia:"
  en_copia="$(quitar -e MUNICIPAL_DATABASE_URL "${orden[@]}" --aplicar "$@")"
  echo "${en_copia/GUARDADO./Guardado en la copia.}"
  unset MUNICIPAL_DATABASE_URL MUNICIPAL_DATABASE_MIGRATOR_URL
  echo "Sobre 1908, sin guardar:"
  en_1908="$(quitar "${orden[@]}" "$@")"
  echo "$en_1908"
  [[ "$(grep SOL- <<<"$en_copia")" == "$(grep SOL- <<<"$en_1908")" ]] || { echo "ERROR: no dio lo mismo"; exit 1; }
  if [[ -n "$guardar" ]]; then
    echo "Sobre 1908, guardando:"
    quitar "${orden[@]}" --aplicar "$@"
  fi
  ls -l "$respaldo"
  ;;
preparar)
  [[ -n "$ORIGEN_DB" ]] || { echo "No se encontró la base de Riva+"; exit 1; }
  docker volume inspect "$ORIGEN_VOLUMEN" >/dev/null
  [[ -e "$TRABAJO" ]] && { echo "Ya hay una copia preparada: correr «limpiar» antes"; exit 1; }
  sello="$(date -u +%Y%m%d-%H%M%S)"
  mkdir -p respaldos "$TRABAJO"/{contenido,informes}
  chmod 711 "$TRABAJO"
  chown 10001:10001 "$TRABAJO/informes"
  imagen="$(docker inspect -f '{{.Image}}' "$ORIGEN_DB")"

  echo "1) Copia de seguridad de las dos bases..."
  db pg_dump -U postgres -Fc municipal > "respaldos/municipal-antes-comercio-$sello.dump"
  docker exec "$ORIGEN_DB" sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' \
    > "respaldos/tarjeta-antes-comercio-$sello.dump"

  echo "2) Archivos (volumen en solo lectura)..."
  docker run --rm --network none -v "$ORIGEN_VOLUMEN:/origen:ro" -v "$TRABAJO/contenido:/copia" \
    --entrypoint sh "$imagen" -c 'cp -a /origen/. /copia/ && chown -R 10001:10001 /copia'
  tar -C "$TRABAJO/contenido" -czf "respaldos/tarjeta-contenido-$sello.tar.gz" .

  echo "3) Copia aislada para leer..."
  python3 -c "import secrets;print(secrets.token_hex(24))" > "$TRABAJO/clave"
  red="$(docker inspect -f '{{range $n, $_ := .NetworkSettings.Networks}}{{println $n}}{{end}}' "$("${C[@]}" ps -q m1908-db)" | head -1)"
  POSTGRES_PASSWORD="$(cat "$TRABAJO/clave")" docker run -d --name "$COPIA" --network "$red" \
    --memory 1g -e POSTGRES_PASSWORD "$imagen" >/dev/null
  # La imagen arranca dos veces la primera vez: se espera al servidor definitivo (el que atiende TCP).
  for _ in $(seq 1 60); do copia pg_isready -q -h 127.0.0.1 -U postgres && break; sleep 2; done
  copia pg_isready -q -h 127.0.0.1 -U postgres || { echo "La copia no arrancó"; exit 1; }
  # Los dueños no hacen falta (--no-owner); los datos sí tienen que entrar todos.
  # Las políticas de acceso nombran roles: se crean vacíos, sin ingreso ni contraseña.
  docker exec "$ORIGEN_DB" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "
    SELECT format(\$\$CREATE ROLE %I NOLOGIN;\$\$, rolname) FROM pg_roles
    WHERE rolname !~ \$\$^pg_|^postgres\$\$ "' | copia psql -q -v ON_ERROR_STOP=1 -U postgres -d postgres
  copia createdb -U postgres --template=template0 tarjeta
  copia pg_restore -U postgres --no-owner --no-privileges --exit-on-error -d tarjeta \
    < "respaldos/tarjeta-antes-comercio-$sello.dump"
  copia psql -q -v ON_ERROR_STOP=1 -U postgres -d tarjeta <<SQL
CREATE ROLE lector_pase LOGIN PASSWORD '$(cat "$TRABAJO/clave")';
GRANT USAGE ON SCHEMA public TO lector_pase;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO lector_pase;
ALTER ROLE lector_pase SET default_transaction_read_only = on;
SQL
  echo "$sello" > "$TRABAJO/sello"
  echo "Cantidades en Riva+:"
  copia psql -U postgres -d tarjeta -c "
    SELECT (SELECT count(*) FROM solicitud) AS solicitudes,
           (SELECT count(*) FROM solicitud_documento) AS documentos,
           (SELECT count(*) FROM habilitacion) AS habilitaciones,
           (SELECT count(*) FROM padron_comercio) AS padron,
           (SELECT count(*) FROM padron_comercio WHERE estado_cruce = 'ENRIQUECIDO') AS investigados,
           (SELECT count(*) FROM prospecto) AS relevados,
           (SELECT count(*) FROM prospecto p WHERE NOT EXISTS
             (SELECT 1 FROM padron_comercio c WHERE c.id_prospecto = p.id::text)
             AND NOT (p.estado_padron = 'INSCRIPTO' AND EXISTS
               (SELECT 1 FROM padron_comercio c WHERE c.inscripcion = p.candidatos_padron->>0))) AS a_investigar"
  ls -l respaldos/*"$sello"*
  ;;
prueba)
  [[ -f "$TRABAJO/sello" ]] || { echo "Falta correr «preparar»"; exit 1; }
  # Cambiar la opción obliga a repetir la prueba y el ensayo.
  rm -f "$TRABAJO"/{prueba-ok,ensayo-ok,sin-decretos}
  case "${2:-}" in
    "") ;;
    --sin-decretos) touch "$TRABAJO/sin-decretos" ;;
    *) echo "Opción desconocida: $2"; exit 1 ;;
  esac
  copiar_1908 "respaldos/municipal-antes-comercio-$(cat "$TRABAJO/sello").dump"
  export DESTINO_COPIA=si
  contar() {
    db psql -U postgres -d pase_prueba -Atc "SELECT concat_ws(' ',
      (SELECT count(*) FROM habilitaciones.solicitud), (SELECT count(*) FROM habilitaciones.solicitud_archivo),
      (SELECT count(*) FROM habilitaciones.habilitacion), (SELECT count(*) FROM habilitaciones.padron),
      (SELECT count(*) FROM habilitaciones.calle), (SELECT count(*) FROM habilitaciones.ruta))"
  }
  correr prueba-1 --aplicar
  una="$(contar)"
  correr prueba-2 --aplicar > /dev/null
  [[ "$una" == "$(contar)" ]] || { echo "ERROR: la segunda corrida duplicó datos"; exit 1; }
  touch "$TRABAJO/prueba-ok"
  echo "Prueba sobre la copia: bien, y la segunda corrida no duplicó nada."
  ;;
ensayo)
  correr ensayo
  touch "$TRABAJO/ensayo-ok"
  ;;
aplicar)
  [[ -f "$TRABAJO/prueba-ok" && -f "$TRABAJO/ensayo-ok" ]] || { echo "Antes tienen que dar bien «prueba» y «ensayo»"; exit 1; }
  [[ -n "$(find "$TRABAJO/sello" -mmin -720)" ]] || { echo "La copia tiene más de 12 horas: preparar de nuevo"; exit 1; }
  [[ "${2:-}" == --autorizado ]] || { echo "Pase real: agregar --autorizado (solo con el OK escrito de Jorgeilla)"; exit 1; }
  correr aplicado --aplicar
  mkdir -p "respaldos/informe-comercio-$(cat "$TRABAJO/sello")"
  cp -r "$TRABAJO/informes/." "respaldos/informe-comercio-$(cat "$TRABAJO/sello")/"
  ;;
limpiar)
  docker rm -fv "$COPIA" >/dev/null 2>&1 || true
  rm -rf -- "$TRABAJO"
  echo "Copia aislada borrada. Las copias de seguridad siguen en respaldos/ (tienen datos personales)."
  ;;
*) sed -n '2,22p' "$0"; exit 1 ;;
esac
