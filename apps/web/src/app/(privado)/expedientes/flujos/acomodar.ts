import type { ClaseCaja } from '@/lib/expedientes';

/** Tamaño de cada caja del lienzo (en puntos del lienzo, antes del zoom). */
export const TAMANO: Record<ClaseCaja, { w: number; h: number }> = {
  inicio: { w: 150, h: 68 },
  fin: { w: 150, h: 68 },
  paso: { w: 230, h: 104 },
  decision: { w: 200, h: 136 },
};

/** Cajas por fila al acomodar, y distancia entre filas y columnas. */
export const POR_FILA = 4;
export const CELDA = { w: 290, h: 190 };

/**
 * Acomoda las cajas en filas de izquierda a derecha, como un texto: al terminar una fila, la
 * flecha baja y sigue al principio de la siguiente («retorno de carro»). El orden es el de
 * lectura: desde el Inicio siguiendo las flechas; al final, las cajas que no se alcanzan.
 */
export function acomodarEnFilas(
  nodos: { id: string; clase: ClaseCaja }[],
  flechas: { source: string; target: string }[],
  porFila = POR_FILA,
): Record<string, { x: number; y: number }> {
  const inicios = nodos.filter((n) => n.clase === 'inicio').map((n) => n.id);
  const orden: string[] = [];
  let frente = inicios.length > 0 ? inicios : nodos.slice(0, 1).map((n) => n.id);
  while (frente.length > 0) {
    const siguiente: string[] = [];
    for (const id of frente) {
      if (orden.includes(id)) continue;
      orden.push(id);
      for (const f of flechas) if (f.source === id && !orden.includes(f.target)) siguiente.push(f.target);
    }
    frente = siguiente;
  }
  for (const n of nodos) if (!orden.includes(n.id)) orden.push(n.id);
  const clase = new Map(nodos.map((n) => [n.id, n.clase]));
  const resultado: Record<string, { x: number; y: number }> = {};
  orden.forEach((id, i) => {
    const t = TAMANO[clase.get(id) ?? 'paso'];
    const fila = Math.floor(i / porFila);
    const columna = i % porFila;
    resultado[id] = {
      x: columna * CELDA.w + Math.round((TAMANO.paso.w - t.w) / 2),
      y: fila * CELDA.h + Math.round((TAMANO.decision.h - t.h) / 2),
    };
  });
  return resultado;
}

/** De qué lado sale y a qué lado llega una flecha, según dónde están las cajas (centros). Si la
 * caja de destino está en otra fila, la flecha baja (o sube); si no, va de costado. */
export function ladosFlecha(a: { x: number; y: number }, b: { x: number; y: number }): [string, string] {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  if (Math.abs(dy) > 90) return dy > 0 ? ['b', 't'] : ['t', 'b'];
  return dx >= 0 ? ['r', 'l'] : ['l', 'r'];
}
