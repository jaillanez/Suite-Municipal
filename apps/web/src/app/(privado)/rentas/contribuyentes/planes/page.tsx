import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import type { PlanesApi } from '@/lib/rentas';

import { accesoRentas, leer } from '../../datos';
import { Impagas } from '../Impagas';

export const metadata: Metadata = { title: 'Planes de pago · Rentas' };

const RUTA = '/rentas/contribuyentes/planes';

export default async function Planes({ searchParams }: { searchParams: Promise<{ todos?: string; pagina?: string }> }) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_contribuyentes) return null;
  const { todos, pagina = '' } = await searchParams;
  const conTodos = todos === 'si';
  const numero = /^[1-9]\d{0,3}$/.test(pagina) ? Number(pagina) : 1;
  const enlace = (t: boolean, p = 1) => {
    const x = new URLSearchParams();
    if (t) x.set('todos', 'si');
    if (p > 1) x.set('pagina', String(p));
    return x.size ? `${RUTA}?${x.toString()}` : RUTA;
  };
  const r = await leer<PlanesApi>(
    `/api/v1/rentas/contribuyentes/planes?solo_impagas=${!conTodos}&pagina=${numero}`,
    'No pudimos cargar los planes de pago.',
  );
  return (
    <section aria-labelledby="t-planes" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="t-planes" className="font-semibold">
          {conTodos ? 'Todos los planes de pago' : 'Planes con cuotas impagas'}
          {r.ok && <span className="font-normal text-suave"> ({r.datos.total})</span>}
        </h2>
        <Link href={enlace(!conTodos)} className="text-sm text-marca-700 underline">
          {conTodos ? 'Ver solo los que tienen cuotas impagas' : 'Ver todos los planes'}
        </Link>
      </div>
      {!r.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {r.mensaje}
        </p>
      ) : r.datos.filas.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          No hay planes {conTodos ? '' : 'con cuotas impagas '}en los informes subidos.
        </p>
      ) : (
        <>
          <ul className="divide-y divide-borde rounded-lg border border-borde bg-white text-sm">
            {r.datos.filas.map((p) => (
              <li key={p.numero} className="grid gap-x-6 gap-y-1 px-4 py-3 sm:grid-cols-[1fr_auto]">
                <div className="min-w-0">
                  <Link
                    href={`/rentas/contribuyentes/${p.nomenclatura}`}
                    prefetch={false}
                    className="font-medium text-marca-700 underline"
                  >
                    {p.titular || 'Sin titular'}
                  </Link>
                  <p className="text-suave">{p.domicilio}</p>
                </div>
                <div className="sm:text-right">
                  <Impagas n={p.impagas} />
                  <p className="mt-1 text-xs text-suave">
                    Plan {p.numero} de {p.cuotas} cuotas
                    {p.emitido_el && `, del ${fechaCalendario(p.emitido_el)}`}
                  </p>
                  <p className="text-xs text-suave">Dato al {fechaCalendario(p.al)}</p>
                </div>
              </li>
            ))}
          </ul>
          {r.datos.total > r.datos.por_pagina && (
            <nav aria-label="Páginas" className="flex items-center justify-between text-sm">
              {numero > 1 ? (
                <Link href={enlace(conTodos, numero - 1)} className="text-marca-700 underline">
                  Anteriores
                </Link>
              ) : (
                <span />
              )}
              <span className="text-suave">
                Página {numero} de {Math.ceil(r.datos.total / r.datos.por_pagina)}
              </span>
              {numero * r.datos.por_pagina < r.datos.total ? (
                <Link href={enlace(conTodos, numero + 1)} className="text-marca-700 underline">
                  Siguientes
                </Link>
              ) : (
                <span />
              )}
            </nav>
          )}
        </>
      )}
    </section>
  );
}
