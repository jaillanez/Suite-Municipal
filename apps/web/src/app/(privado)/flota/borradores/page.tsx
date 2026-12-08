import type { Metadata } from 'next';

import type { BorradorApi } from '@/lib/flota';

import { accesoFlota, leer } from '../datos';
import { ListaBorradores } from './ListaBorradores';

export const metadata: Metadata = { title: 'Borradores · Flota' };

export default async function Borradores() {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const lista = await leer<BorradorApi[]>('/api/v1/flota/borradores', 'No pudimos cargar los borradores.');
  return (
    <section aria-labelledby="t-borradores" className="rounded-lg border border-borde bg-white p-4">
      <h2 id="t-borradores" className="font-semibold">
        Borradores
      </h2>
      <p className="mt-1 text-sm text-suave">
        Unidades recién dadas de alta o importadas que falta revisar. Al confirmarlas pasan a «Activa», reciben su código
        interno (FL-sede-tipo-número) y sus datos quedan confirmados: una planilla posterior ya no los pisa.
      </p>
      {!lista.ok ? (
        <p role="alert" className="mt-3 text-sm text-error">
          {lista.mensaje}
        </p>
      ) : lista.datos.length === 0 ? (
        <p className="mt-3 text-sm text-suave">No hay borradores pendientes.</p>
      ) : (
        <ListaBorradores borradores={lista.datos} opera={acceso.datos.opera} />
      )}
    </section>
  );
}
