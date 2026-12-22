'use client';

/** Último recurso: falla de la página raíz. Sin esto, Next.js muestra su propio aviso en inglés. */
export default function ErrorTotal({ reset }: { error: Error; reset: () => void }) {
  return (
    <html lang="es-AR">
      <body style={{ fontFamily: 'system-ui, sans-serif', maxWidth: '32rem', margin: '4rem auto', padding: '0 1rem' }}>
        <h1>Algo no salió bien</h1>
        <p>No pudimos abrir el sistema. Intentá de nuevo; si el problema sigue, avisá al área de sistemas.</p>
        <button type="button" onClick={reset}>
          Reintentar
        </button>
      </body>
    </html>
  );
}
