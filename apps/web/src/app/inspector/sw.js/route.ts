/**
 * Programa que el navegador deja instalado para que /inspector abra sin señal. Guarda la página y
 * sus archivos; los datos los guarda la página (lib/inspector/almacen.ts).
 *
 * - La página se pide siempre a la red; si no contesta, se usa la última guardada.
 * - Los archivos de /_next/static tienen un nombre distinto en cada versión: van primero los guardados.
 * - La página le pasa la lista de lo que cargó: se guarda eso y se borra lo de versiones viejas.
 */
const PROGRAMA = `
const CAJA = 'inspector-1908';
const PAGINA = '/inspector';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

self.addEventListener('message', (e) => {
  const archivos = e.data && e.data.archivos;
  if (!Array.isArray(archivos)) return;
  e.waitUntil((async () => {
    const caja = await caches.open(CAJA);
    const pagina = await fetch(PAGINA, { redirect: 'manual' }).catch(() => null);
    const faltan = [];
    for (const url of archivos) if (!(await caja.match(url))) faltan.push(url);
    await caja.addAll(faltan);
    if (pagina && pagina.status === 200) await caja.put(PAGINA, pagina);
    for (const r of await caja.keys()) {
      const ruta = new URL(r.url).pathname;
      if (ruta !== PAGINA && !archivos.includes(ruta)) await caja.delete(r);
    }
    if (e.source) e.source.postMessage({ listo: Boolean(await caja.match(PAGINA)) });
  })());
});

async function abrirPagina(pedido) {
  const control = new AbortController();
  const reloj = setTimeout(() => control.abort(), 8000);
  try {
    return await fetch(pedido, { signal: control.signal });
  } catch (error) {
    const guardada = await caches.match(PAGINA);
    if (guardada) return guardada;
    throw error;
  } finally {
    clearTimeout(reloj);
  }
}

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (e.request.mode === 'navigate' && url.pathname === PAGINA) {
    e.respondWith(abrirPagina(e.request));
  } else if (url.pathname.startsWith('/_next/static/')) {
    e.respondWith(caches.match(url.pathname).then((r) => r || fetch(e.request)));
  }
});
`;

export function GET(): Response {
  return new Response(PROGRAMA, {
    headers: {
      'Content-Type': 'text/javascript; charset=utf-8',
      'Cache-Control': 'no-cache',
      'Service-Worker-Allowed': '/inspector',
    },
  });
}
