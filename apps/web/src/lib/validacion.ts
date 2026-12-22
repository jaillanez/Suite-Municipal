/**
 * Mensajes de los controles del navegador («completá este campo») en castellano. El navegador los
 * escribe en el idioma del equipo; con esto se ven igual en todos.
 */

type Controles = Partial<Record<Exclude<keyof ValidityState, 'valid'>, boolean>>;

export interface DatosCampo {
  tipo: string;
  largo: number;
  min?: string;
  max?: string;
  minLargo?: number;
  maxLargo?: number;
  patron?: string;
  /** Texto de `title`: explica el formato pedido cuando el campo tiene `pattern`. */
  titulo?: string;
}

const LETRAS_O_NUMEROS: Record<string, string> = {
  '\\d': 'números',
  '[0-9]': 'números',
  '[A-Za-z0-9]': 'letras o números',
  '[A-Za-zÑñ]': 'letras',
};

/** Explica un `pattern` simple («\\d{1,6}» → «Escribí hasta 6 números, sin puntos ni espacios.»). */
function explicarFormato(patron: string): string {
  const p = /^(\\d|\[[^\]]+\])\{(\d+)(?:,(\d+))?\}$/.exec(patron);
  const que = p && LETRAS_O_NUMEROS[p[1] ?? ''];
  if (!p || !que) return 'Lo escrito no tiene el formato pedido.';
  const cuantos = !p[3] ? p[2] : p[2] === '1' ? `hasta ${p[3]}` : `entre ${p[2]} y ${p[3]}`;
  return `Escribí ${cuantos} ${que}, sin puntos ni espacios.`;
}

export function mensajeValidacion(v: Controles, d: DatosCampo): string {
  if (v.valueMissing) {
    if (d.tipo === 'checkbox') return 'Marcá esta casilla para continuar.';
    if (d.tipo === 'radio') return 'Elegí una de las opciones.';
    if (d.tipo === 'file') return 'Elegí un archivo.';
    if (d.tipo.startsWith('select')) return 'Elegí una opción de la lista.';
    return 'Completá este campo.';
  }
  if (v.badInput) return d.tipo === 'number' ? 'Escribí un número.' : 'Revisá lo que escribiste.';
  if (v.typeMismatch) {
    if (d.tipo === 'email') return 'Escribí un correo válido, por ejemplo nombre@correo.com.';
    if (d.tipo === 'url') return 'Escribí una dirección web completa, por ejemplo https://ejemplo.com.';
    return 'Revisá lo que escribiste.';
  }
  if (v.patternMismatch) return d.titulo || explicarFormato(d.patron ?? '');
  if (v.tooShort) return `Escribí al menos ${d.minLargo} caracteres (ahora hay ${d.largo}).`;
  if (v.tooLong) return `Escribí como máximo ${d.maxLargo} caracteres (ahora hay ${d.largo}).`;
  if (v.rangeUnderflow) return `El valor tiene que ser ${d.min} o más.`;
  if (v.rangeOverflow) return `El valor tiene que ser ${d.max} o menos.`;
  if (v.stepMismatch) return 'Escribí un número entero, sin decimales.';
  return 'Revisá este campo.';
}
