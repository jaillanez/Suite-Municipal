/**
 * Modelos de nota: cuál sugerir según el momento del expediente y búsqueda que tolera errores de
 * ortografía («exsimision», «desglose de folio», «dictamen asesoria»).
 */

export interface ModeloBuscable {
  clave: string;
  titulo: string;
  /** Texto plano del modelo (para buscar también por lo que dice). */
  texto?: string;
  /** Palabras del asunto, separadas por coma (Configuración). */
  palabras?: string | null;
  inicio?: boolean;
  tipo_codigo?: string | null;
  oficina_codigo?: string | null;
}

/** Momento del expediente en el que se escribe la nota. */
export interface ContextoNota {
  /** Es la nota que inicia el expediente (todavía no tiene actuaciones). */
  inicial: boolean;
  /** Tipo de trámite del expediente (por ejemplo COMPRA). null: sin tipo. */
  tipo: string | null;
  tipoNombre?: string | null;
  /** Oficina que escribe la nota (la que tiene el expediente). */
  oficina: string;
  oficinaNombre?: string;
  /** Textos que describen el momento: asunto, tarea del paso, próximo paso. */
  textos: string[];
}

const VACIAS = new Set([
  'de', 'del', 'la', 'el', 'los', 'las', 'y', 'e', 'a', 'al', 'en', 'para', 'por', 'que', 'con', 'o', 'u', 'un',
  'una', 'se', 'su', 'sus', 'lo',
]);

/** Minúsculas, sin tildes, y las letras que suenan igual en castellano unificadas. */
export function normalizar(texto: string): string {
  return texto
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9ñ\s]/g, ' ')
    .replace(/ñ/g, 'n')
    .replace(/ll/g, 'y')
    .replace(/qu/g, 'k')
    .replace(/c([eiy])/g, 's$1')
    .replace(/c/g, 'k')
    .replace(/(^|[^k])h/g, '$1')
    .replace(/kh/g, 'ch')
    .replace(/v/g, 'b')
    .replace(/[zx]/g, 's')
    .replace(/(.)\1+/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

function palabrasDe(texto: string): string[] {
  return normalizar(texto)
    .split(' ')
    .filter((p) => p.length > 1 && !VACIAS.has(p));
}

/** Distancia de edición con transposiciones (Damerau-Levenshtein restringida). */
export function distancia(a: string, b: string): number {
  const ancho = b.length + 1;
  const d = new Array<number>((a.length + 1) * ancho).fill(0);
  const v = (i: number, j: number) => d[i * ancho + j] ?? 0;
  for (let i = 0; i <= a.length; i++) d[i * ancho] = i;
  for (let j = 0; j <= b.length; j++) d[j] = j;
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      const costo = a[i - 1] === b[j - 1] ? 0 : 1;
      let mejor = Math.min(v(i - 1, j) + 1, v(i, j - 1) + 1, v(i - 1, j - 1) + costo);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) mejor = Math.min(mejor, v(i - 2, j - 2) + 1);
      d[i * ancho + j] = mejor;
    }
  }
  return v(a.length, b.length);
}

/** Qué tan bien una palabra buscada coincide con alguna palabra del texto (0 = nada, 1 = exacta). */
function coincidencia(buscada: string, palabras: string[]): number {
  const tolerancia = buscada.length <= 3 ? 0 : buscada.length <= 5 ? 1 : 2;
  let mejor = 0;
  for (const p of palabras) {
    if (p === buscada) return 1;
    if (p.startsWith(buscada)) {
      mejor = Math.max(mejor, 0.9);
      continue;
    }
    const d = Math.min(distancia(buscada, p), buscada.length >= 4 ? distancia(buscada, p.slice(0, buscada.length)) : 99);
    if (d <= tolerancia) mejor = Math.max(mejor, 0.8 - d * 0.15);
  }
  return mejor;
}

/**
 * Busca modelos por título, palabras y texto. Cada palabra buscada tiene que aparecer (con errores
 * de ortografía tolerados); si ningún modelo tiene todas, se muestran los que tienen más.
 */
export function buscarModelos<T extends ModeloBuscable>(consulta: string, modelos: T[]): T[] {
  const buscadas = palabrasDe(consulta);
  if (buscadas.length === 0) return modelos;
  const puntuados = modelos.map((m) => {
    const titulo = palabrasDe(m.titulo);
    const palabras = palabrasDe(m.palabras ?? '');
    const texto = palabrasDe((m.texto ?? '').slice(0, 1500));
    let total = 0;
    let encontradas = 0;
    for (const b of buscadas) {
      const c = Math.max(coincidencia(b, titulo), coincidencia(b, palabras) * 0.8, coincidencia(b, texto) * 0.5);
      if (c > 0) encontradas++;
      total += c;
    }
    return { m, total, encontradas };
  });
  const maximo = Math.max(...puntuados.map((p) => p.encontradas));
  if (maximo === 0) return [];
  const minimo = maximo === buscadas.length ? buscadas.length : Math.max(1, Math.ceil(buscadas.length / 2));
  return puntuados
    .filter((p) => p.encontradas >= minimo)
    .sort((a, b) => b.encontradas - a.encontradas || b.total - a.total || a.m.titulo.localeCompare(b.m.titulo))
    .map((p) => p.m);
}

export interface Sugerido<T> {
  modelo: T;
  /** Por qué se eligió, en palabras simples («es la nota de inicio · trámite Compra»). */
  motivo: string;
}

/**
 * El modelo que corresponde al momento del expediente: la nota de inicio, el tipo de trámite, la
 * oficina que escribe y las palabras del asunto. null si ninguno corresponde con seguridad.
 */
export function elegirSugerido<T extends ModeloBuscable>(modelos: T[], ctx: ContextoNota): Sugerido<T> | null {
  const textos = palabrasDe(ctx.textos.join(' '));
  let mejor: { m: T; puntos: number; motivos: string[] } | null = null;
  for (const m of modelos) {
    let puntos = 0;
    const motivos: string[] = [];
    if (m.inicio) {
      if (ctx.inicial) {
        puntos += 6;
        motivos.push('es la nota de inicio');
      } else puntos -= 6;
    } else if (ctx.inicial) puntos -= 2;
    if (m.tipo_codigo) {
      if (m.tipo_codigo === ctx.tipo) {
        puntos += 4;
        motivos.push(`trámite ${ctx.tipoNombre ?? m.tipo_codigo}`);
      } else if (ctx.tipo) puntos -= 4;
    }
    if (m.oficina_codigo) {
      if (m.oficina_codigo === ctx.oficina) {
        puntos += 3;
        motivos.push(`lo escribe ${ctx.oficinaNombre ?? m.oficina_codigo}`);
      } else puntos -= 2;
    }
    let deAsunto = 0;
    const halladas: string[] = [];
    for (const palabra of (m.palabras ?? '').split(',')) {
      const limpia = palabra.trim();
      const p = palabrasDe(limpia);
      if (p.length > 0 && p.every((x) => coincidencia(x, textos) >= 0.65)) {
        deAsunto += 2;
        halladas.push(limpia);
      }
    }
    if (deAsunto > 0) {
      puntos += Math.min(deAsunto, 4);
      motivos.push(`el asunto habla de «${halladas[0]}»`);
    }
    // El paso del recorrido o el próximo paso nombran lo que hay que escribir.
    const titulo = palabrasDe(m.titulo);
    let delPaso = 0;
    for (const t of textos) if (coincidencia(t, titulo) >= 0.8) delPaso++;
    puntos += Math.min(delPaso * 0.5, 2);
    if (!mejor || puntos > mejor.puntos) mejor = { m, puntos, motivos };
  }
  if (!mejor || mejor.puntos < 3 || mejor.motivos.length === 0) return null;
  return { modelo: mejor.m, motivo: mejor.motivos.join(' · ') };
}
