/** Deja la página guardada para abrirla sin señal. Avisa cuando quedó lista. */
export function prepararSinSenal(alEstarLista: () => void): () => void {
  // En desarrollo los archivos cambian a cada rato y conservan el nombre: guardarlos confunde.
  if (!('serviceWorker' in navigator) || process.env.NODE_ENV !== 'production') return () => undefined;
  const sw = navigator.serviceWorker;
  const alContestar = (e: MessageEvent<{ listo?: boolean }>) => {
    if (e.data.listo) alEstarLista();
  };
  sw.addEventListener('message', alContestar);
  void sw
    .register('/inspector/sw.js', { scope: '/inspector' })
    .then(() => sw.ready)
    .then((r) => {
      const archivos = [
        ...Array.from(document.scripts, (s) => s.src),
        ...Array.from(document.querySelectorAll<HTMLLinkElement>('link[href]'), (l) => l.href),
        ...performance.getEntriesByType('resource').map((e) => e.name),
      ]
        .filter(Boolean)
        .map((u) => new URL(u, location.href))
        .filter((u) => u.origin === location.origin && u.pathname.startsWith('/_next/static/'))
        .map((u) => u.pathname);
      r.active?.postMessage({ archivos: [...new Set(archivos)] });
    })
    .catch(() => undefined); // sin esto la pantalla anda igual, pero necesita señal para abrirse
  return () => sw.removeEventListener('message', alContestar);
}
