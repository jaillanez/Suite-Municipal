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

// --- Fechas escritas a mano (día/mes/año) --------------------------------------------------------
// Los campos de fecha del navegador se muestran en el idioma del equipo (en inglés, mes/día/año).
// Por eso los formularios usan `CampoFecha`, que se apoya en estas funciones.

export const MESES = [
  'enero',
  'febrero',
  'marzo',
  'abril',
  'mayo',
  'junio',
  'julio',
  'agosto',
  'septiembre',
  'octubre',
  'noviembre',
  'diciembre',
] as const;

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;

/** Arma `aaaa-mm-dd` si el día existe en el calendario; si no, ''. */
export function isoDe(anio: number, mes: number, dia: number): string {
  if (anio < 1000 || anio > 9999 || mes < 1 || mes > 12 || dia < 1) return '';
  if (dia > new Date(Date.UTC(anio, mes, 0)).getUTCDate()) return '';
  return `${anio}-${String(mes).padStart(2, '0')}-${String(dia).padStart(2, '0')}`;
}

/** Lo escrito como día/mes/año → `aaaa-mm-dd`, o '' si está incompleto o no existe. */
export function leerFecha(texto: string): string {
  const p = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(texto.trim());
  return p ? isoDe(Number(p[3]), Number(p[2]), Number(p[1])) : '';
}

/**
 * Acomoda lo que se va escribiendo: pone las barras solas («22122026» → «22/12/2026») y acepta
 * también guiones, puntos o espacios. Una fecha pegada como `aaaa-mm-dd` se da vuelta.
 */
export function acomodarFecha(texto: string): string {
  if (ISO.test(texto.trim())) return fechaCalendario(texto.trim());
  const largos = [2, 2, 4];
  const partes = [''];
  for (const c of texto) {
    const ultima = partes[partes.length - 1] ?? '';
    if (/\d/.test(c)) {
      if (ultima.length < (largos[partes.length - 1] ?? 0)) partes[partes.length - 1] = ultima + c;
      else if (partes.length < 3) partes.push(c);
    } else if (/[/\-. ]/.test(c) && ultima && partes.length < 3) partes.push('');
  }
  return partes.join('/');
}

/** Al salir del campo: completa ceros y el año de dos cifras («1/2/26» → «01/02/2026»). */
export function completarFecha(texto: string): string {
  const p = /^(\d{1,2})\/(\d{1,2})\/(\d{2}|\d{4})$/.exec(texto.trim());
  if (!p) return texto;
  const anio = p[3]?.length === 2 ? `20${p[3]}` : p[3];
  return `${p[1]?.padStart(2, '0')}/${p[2]?.padStart(2, '0')}/${anio}`;
}

/** Por qué no sirve la fecha escrita, o '' si está bien. Vacía está bien: de eso se ocupa `required`. */
export function errorFecha(texto: string, min?: string, max?: string): string {
  if (!texto.trim()) return '';
  const iso = leerFecha(texto);
  if (!iso) {
    return /^\d{1,2}\/\d{1,2}\/\d{4}$/.test(texto.trim())
      ? 'Esa fecha no existe. Revisá el día y el mes.'
      : 'Escribí la fecha completa: día/mes/año, por ejemplo 22/12/2026.';
  }
  if (min && iso < min) return `La fecha no puede ser anterior al ${fechaCalendario(min)}.`;
  if (max && iso > max) return `La fecha no puede ser posterior al ${fechaCalendario(max)}.`;
  return '';
}

/** Suma días a una fecha calendario. */
export function sumarDias(iso: string, dias: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + dias);
  return d.toISOString().slice(0, 10);
}

/** Suma meses sin pasarse del último día (31/01 + 1 mes = 28/02). */
export function sumarMeses(iso: string, meses: number): string {
  const [a = 0, m = 0, d = 0] = iso.split('-').map(Number);
  const total = a * 12 + (m - 1) + meses;
  const anio = Math.floor(total / 12);
  const mes = (total % 12) + 1;
  return isoDe(anio, mes, Math.min(d, new Date(Date.UTC(anio, mes, 0)).getUTCDate()));
}

/** Semanas del mes de una fecha, de lunes a domingo; null en los días de otros meses. */
export function semanasDelMes(iso: string): (string | null)[][] {
  const [a = 0, m = 0] = iso.split('-').map(Number);
  const dias = new Date(Date.UTC(a, m, 0)).getUTCDate();
  const vacios = (new Date(Date.UTC(a, m - 1, 1)).getUTCDay() + 6) % 7;
  const celdas: (string | null)[] = Array.from({ length: vacios }, () => null);
  for (let d = 1; d <= dias; d++) celdas.push(isoDe(a, m, d));
  while (celdas.length % 7) celdas.push(null);
  return Array.from({ length: celdas.length / 7 }, (_, i) => celdas.slice(i * 7, i * 7 + 7));
}

/** Hora de 24 horas mientras se escribe: «0730» → «07:30». */
export function acomodarHora(texto: string): string {
  const [h = '', ...resto] = texto.replace(/[^\d:.]/g, '').split(/[:.]/);
  if (resto.length) return `${h.slice(0, 2)}:${resto.join('').slice(0, 2)}`;
  return h.length > 2 ? `${h.slice(0, 2)}:${h.slice(2, 4)}` : h;
}

/** «7:30» → «07:30»; '' si no es una hora de 00:00 a 23:59. */
export function leerHora(texto: string): string {
  const p = /^(\d{1,2}):(\d{2})$/.exec(texto.trim());
  return p && Number(p[1]) < 24 && Number(p[2]) < 60 ? `${p[1]?.padStart(2, '0')}:${p[2]}` : '';
}

export function errorHora(texto: string): string {
  return !texto.trim() || leerHora(texto) ? '' : 'Escribí la hora de 00:00 a 23:59, por ejemplo 14:30.';
}
