/** Lo único que el sitio comercio.rivadavia.gob.ar le puede pedir a 1908. */
const RUTAS: [metodo: string, patron: RegExp][] = [
  ['GET', /^solicitudes\/(documentos|sugerencias|calles)$/],
  ['GET', /^solicitudes\/seguimiento\/[^/]{1,40}$/],
  ['GET', /^habilitaciones\/verificar\/[^/]{1,40}$/],
  ['POST', /^solicitudes$/],
  ['POST', /^solicitudes\/[^/]{1,40}\/documento$/],
];

/** Dirección en la API para un pedido del sitio, o null si no es una de las permitidas. */
export function rutaDelSitio(metodo: string, partes: string[]): string | null {
  if (partes.some((p) => !/^[\w -]+$/.test(p))) return null; // sin barras ni puntos: no puede salirse de acá
  const ruta = partes.map((p) => encodeURIComponent(p)).join('/');
  return RUTAS.some(([m, patron]) => m === metodo && patron.test(ruta)) ? ruta : null;
}
