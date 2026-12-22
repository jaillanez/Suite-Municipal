const ZONA = 'America/Argentina/San_Juan';

/** dd/mm/aaaa hh:mm en hora de San Juan. */
export function fechaHora(iso: string): string {
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) return '';
  const partes = new Intl.DateTimeFormat('es-AR', {
    timeZone: ZONA,
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(fecha);
  const p = (tipo: string) => partes.find((x) => x.type === tipo)?.value ?? '';
  return `${p('day')}/${p('month')}/${p('year')} ${p('hour')}:${p('minute')}`;
}

/** Fecha calendario `aaaa-mm-dd` (sin hora) → dd/mm/aaaa, sin pasar por zonas horarias. */
export function fechaCalendario(iso: string | null): string {
  if (!iso) return '';
  const [a, m, d] = iso.split('-');
  return a && m && d ? `${d}/${m}/${a}` : '';
}

/** Instante → `aaaa-mm-ddThh:mm` en hora de San Juan, para un campo de fecha y hora. */
export function paraCampoFechaHora(iso: string): string {
  const [fecha, hora] = fechaHora(iso).split(' ');
  const [d, m, a] = (fecha ?? '').split('/');
  return d && m && a && hora ? `${a}-${m}-${d}T${hora.replace(/^24/, '00')}` : '';
}

/** Hoy en San Juan, como `AAAA-MM-DD`. */
export function hoySanJuan(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(new Date());
}
