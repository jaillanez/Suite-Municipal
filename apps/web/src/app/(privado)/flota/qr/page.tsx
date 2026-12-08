import type { Metadata } from 'next';
import Link from 'next/link';

import type { EtiquetaQrApi } from '@/lib/flota';

import { Imprimir } from '../../tesoreria/Imprimir';
import { accesoFlota, leer } from '../datos';

export const metadata: Metadata = { title: 'Imprimir QR · Flota' };

/** Hoja para imprimir las etiquetas QR de las unidades elegidas en el padrón o en la ficha. */
export default async function HojaQr({ searchParams }: { searchParams: Promise<{ ids?: string }> }) {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { ids = '' } = await searchParams;
  const lista = ids
    .split(',')
    .map((i) => i.trim())
    .filter(Boolean);
  if (lista.length === 0) {
    return (
      <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
        Elegí las unidades en el{' '}
        <Link href="/flota" className="underline">
          padrón
        </Link>{' '}
        y tocá «Imprimir QR».
      </p>
    );
  }
  const etiquetas = await leer<EtiquetaQrApi[]>(
    `/api/v1/flota/qr?ids=${encodeURIComponent(lista.join(','))}`,
    'No pudimos generar los QR.',
  );
  if (!etiquetas.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {etiquetas.mensaje}
      </p>
    );
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <p className="text-sm text-suave">
          {etiquetas.datos.length} etiqueta(s). Al escanear el QR se ve la patente, el tipo, la sede y el teléfono de
          Flota; nada más.
        </p>
        <Imprimir />
      </div>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 print:grid-cols-3 print:gap-2">
        {etiquetas.datos.map((e) => (
          <li key={e.id} className="break-inside-avoid rounded-md border border-borde bg-white p-3 text-center">
            {/* El SVG lo genera la API a partir de la dirección pública de la unidad. */}
            <div className="mx-auto w-36 [&>svg]:h-auto [&>svg]:w-full" dangerouslySetInnerHTML={{ __html: e.svg }} />
            <p className="mt-2 text-lg font-semibold tracking-wide">{e.dominio_visible || 'Sin patente'}</p>
            {e.codigo && <p className="font-mono text-sm">{e.codigo}</p>}
            {e.sede && <p className="text-xs text-suave">{e.sede}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
