import type { Metadata } from 'next';

export const metadata: Metadata = { title: 'DDJJ · Comercio' };

/** Opción pedida por el municipio antes de definir el trámite: no hay nada para cargar todavía. */
export default function PaginaDdjj() {
  return (
    <section aria-labelledby="t-ddjj" className="rounded-md border border-borde bg-white p-4">
      <h2 id="t-ddjj" className="font-semibold">
        Declaraciones juradas
      </h2>
      <p className="mt-1 text-sm">Todavía no está disponible.</p>
    </section>
  );
}
