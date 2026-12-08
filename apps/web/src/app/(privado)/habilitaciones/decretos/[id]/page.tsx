import type { Metadata } from 'next';
import Link from 'next/link';

import type { DecretoImprimibleApi } from '@/lib/habilitaciones';

import { Imprimir } from '../../../tesoreria/Imprimir';
import { accesoHabilitaciones, leer } from '../../datos';

export const metadata: Metadata = { title: 'Decreto · Habilitaciones' };

/** El decreto tal como se registró (si después cambia la plantilla, este texto no cambia). */
export default async function Decreto({ params }: { params: Promise<{ id: string }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const r = await leer<DecretoImprimibleApi>(
    `/api/v1/habilitaciones/decretos/${encodeURIComponent(id)}`,
    'No pudimos cargar el decreto.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const d = r.datos;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <p className="text-sm text-suave">
          Decreto {d.numero} · {d.nombre}
        </p>
        <div className="flex items-center gap-3">
          <Link href="/habilitaciones" className="text-sm text-marca-700 underline">
            Volver
          </Link>
          <Imprimir />
        </div>
      </div>
      <article className="mx-auto max-w-2xl whitespace-pre-line rounded-lg border border-borde bg-white p-8 font-serif leading-relaxed print:border-0 print:p-0">
        {d.texto}
      </article>
    </div>
  );
}
