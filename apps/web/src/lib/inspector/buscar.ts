/**
 * Búsqueda de comercios sin señal, con el mismo criterio que el servidor (padrón): inscripción o CUIT
 * exactos primero, después por parecido, que tolera errores de tipeo. La normalización es la de
 * `habilitaciones/domain/texto.py`: si cambia una regla allá, cambia acá.
 */

export interface ComercioLocal {
  id: string;
  inscripto: boolean;
  relevado: boolean;
  inscripcion: string;
  cuit: string;
  nombre: string;
  titular: string;
  domicilio: string;
  rubro: string;
  texto: string;
}

const LETRAS: Record<string, string> = { á: 'a', é: 'e', í: 'i', ó: 'o', ú: 'u', ü: 'u', ñ: 'n' };

export function normalizar(texto: string): string {
  return texto
    .trim()
    .toLowerCase()
    .replace(/[áéíóúüñ]/g, (c) => LETRAS[c] ?? c)
    .replace(/[^a-z0-9 ]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function trigramas(texto: string): Set<string> {
  const salida = new Set<string>();
  for (const palabra of texto.split(' ')) {
    if (!palabra) continue;
    const p = `  ${palabra} `;
    for (let i = 0; i + 3 <= p.length; i++) salida.add(p.slice(i, i + 3));
  }
  return salida;
}

function parecido(a: Set<string>, b: Set<string>): number {
  if (a.size === 0 || b.size === 0) return 0;
  let comunes = 0;
  for (const t of a) if (b.has(t)) comunes += 1;
  return comunes / (a.size + b.size - comunes);
}

/** El mejor parecido de `q` con un tramo seguido de palabras de `texto`, como `word_similarity`. */
export function parecidoDePalabras(q: string, texto: string): number {
  const palabras = texto.split(' ').filter(Boolean);
  const buscado = trigramas(q);
  const cuantas = q.split(' ').filter(Boolean).length;
  let mejor = 0;
  for (let i = 0; i < palabras.length; i++) {
    for (let largo = 1; largo <= cuantas + 1 && i + largo <= palabras.length; largo++) {
      mejor = Math.max(mejor, parecido(buscado, trigramas(palabras.slice(i, i + largo).join(' '))));
    }
  }
  return mejor;
}

const UMBRAL = 0.4;

export function buscarComercios(comercios: readonly ComercioLocal[], q: string, limite = 40): ComercioLocal[] {
  const crudo = q.trim().replace(/\s+/g, ' ');
  const limpio = normalizar(crudo);
  if (limpio.length < 3 && !/^\d+$/.test(crudo)) return [];
  const numeros = crudo.replace(/\D/g, '');
  return comercios
    .map((c) => {
      const exacto = c.inscripcion === crudo || (numeros.length === 11 && c.cuit === numeros);
      return { c, exacto, puntos: parecidoDePalabras(limpio, c.texto) };
    })
    .filter((x) => x.exacto || x.puntos >= UMBRAL)
    .sort(
      (a, b) =>
        Number(b.exacto) - Number(a.exacto) ||
        b.puntos - a.puntos ||
        Number(b.c.inscripto) - Number(a.c.inscripto) ||
        a.c.nombre.localeCompare(b.c.nombre),
    )
    .slice(0, limite)
    .map((x) => x.c);
}
