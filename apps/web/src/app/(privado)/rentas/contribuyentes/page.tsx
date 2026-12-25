import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_PRINCIPAL } from '@/components/Modal';
import type { ResumenContribuyentesApi } from '@/lib/rentas';

import { accesoRentas, leer } from '../datos';
import { Buscador } from './Buscador';

export const metadata: Metadata = { title: 'Contribuyentes · Rentas' };

export default async function Contribuyentes() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_contribuyentes) return null;
  const r = await leer<ResumenContribuyentesApi>(
    '/api/v1/rentas/contribuyentes/resumen',
    'No pudimos cargar los contribuyentes.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const datos: [string, number][] = [
    ['Inmuebles', r.datos.inmuebles],
    ['Con el detalle de cuotas', r.datos.cuentas],
    ['Planes de pago', r.datos.planes],
    ['Planes con cuotas impagas', r.datos.planes_con_impagas],
  ];
  return (
    <>
      {r.datos.inmuebles === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm">
          Todavía no hay inmuebles.{' '}
          {acceso.datos.opera ? (
            <>
              Subí el padrón, una cuenta corriente o los planes en{' '}
              <Link href="/rentas/contribuyentes/informes" className="text-marca-700 underline">
                Informes subidos
              </Link>
              .
            </>
          ) : (
            'Los informes los sube la oficina de Rentas.'
          )}
        </p>
      ) : (
        <dl className="grid gap-3 grid-cols-2 lg:grid-cols-4">
          {datos.map(([etiqueta, n]) => (
            <div key={etiqueta} className="flex flex-col-reverse rounded-lg border border-borde bg-white p-4">
              <dt className="text-sm text-suave">{etiqueta}</dt>
              <dd className="text-2xl font-semibold tabular-nums">{n.toLocaleString('es-AR')}</dd>
            </div>
          ))}
        </dl>
      )}
      {acceso.datos.opera && (
        <Link href="/rentas/contribuyentes/personas/nueva" className={`${CLASE_BOTON_PRINCIPAL} inline-block`}>
          Nuevo contribuyente
        </Link>
      )}
      <Buscador cuentas={r.datos.cuentas} />
    </>
  );
}
