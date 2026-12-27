#!/usr/bin/env bash
# Copia de seguridad diaria de 1908 y de sus cuentas. Correr como root en /opt/municipal-pruebas.
#   bash respaldo-diario.sh             Hace la copia de hoy, la revisa y borra las diarias de más de 14 días.
#   bash respaldo-diario.sh programar   La deja todos los días a las 3:00 (hora de San Juan).
#   bash respaldo-diario.sh quitar      Deja de hacerla. Las copias quedan.
# Tienen datos personales: solo las lee root. Quedan en este mismo servidor: si se pierde el servidor,
# se pierden también, así que conviene llevar una afuera.
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(pwd)" == /opt/municipal-pruebas ]] || { echo "Correr desde /opt/municipal-pruebas"; exit 1; }
umask 077
TAREA=/etc/cron.d/m1908-respaldo
case "${1:-}" in
  programar)
    printf '%s\n' 'SHELL=/bin/bash' 'PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin' \
      '0 6 * * * root bash /opt/municipal-pruebas/respaldo-diario.sh 2>&1 | logger -t m1908-respaldo' > "$TAREA"
    chmod 644 "$TAREA"
    [[ "$(date +%z)" == +0000 ]] || echo "OJO: el servidor no usa hora UTC; la copia sale a las 6:00 de su hora."
    echo "Programada."; exit 0 ;;
  quitar) rm -f "$TAREA"; echo "Ya no se hace."; exit 0 ;;
  '') ;;
  *) sed -n '2,7p' "$0"; exit 1 ;;
esac
D=respaldos/diarios
mkdir -p "$D"
C=(docker compose --env-file .env -f compose.yml)
for base in municipal keycloak; do
  f="$D/$base-$(date +%Y%m%d-%H%M%S).dump"
  "${C[@]}" exec -T m1908-db pg_dump -U postgres -Fc "$base" > "$f.parcial"
  "${C[@]}" exec -T m1908-db pg_restore --list < "$f.parcial" | grep -c 'TABLE DATA' > /dev/null || { echo "La copia de $base salió mal"; exit 1; }
  mv "$f.parcial" "$f"
  echo "Copia de $base: $(du -h "$f" | cut -f1)"
done
# Recién después de que las dos salieron bien se borran las viejas.
find "$D" -name '*.dump' -mtime +14 -delete
