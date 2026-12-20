import type { Metadata } from 'next';
import Link from 'next/link';

import type { ReciboApi } from '@/lib/bancos';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';

import { Imprimir } from '../../../Imprimir';
import { leer } from '../../../datos';

export const metadata: Metadata = { title: 'Recibo de caja' };

/** Recibo de un cobro de la caja, para imprimir y entregar a quien pagó. */
export default async function Recibo({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const r = await leer<ReciboApi>(`/api/v1/caja/recibos/${encodeURIComponent(id)}`, 'No pudimos cargar el recibo.');
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const c = r.datos;
  const municipio = await datosMunicipio();
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/tesoreria/caja" className="text-sm text-marca-700 underline">
          Volver a Caja
        </Link>
        <Imprimir />
      </div>
      <article className="mx-auto max-w-2xl rounded-lg border border-borde bg-white p-6 text-sm print:border-0 print:p-0">
        <header className="flex flex-col gap-3 border-b border-borde pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-base font-semibold uppercase">
              Municipalidad{municipio ? ` de ${municipio.nombre}` : ''}
            </p>
            <p>Tesorería · {c.caja}</p>
          </div>
          <div className="rounded-md border border-borde px-4 py-2 text-right">
            <p className="text-xs uppercase text-suave">Recibo</p>
            <p className="text-xl font-semibold">N.º {c.recibo}</p>
            <p>Fecha {fechaCalendario(c.fecha)}</p>
          </div>
        </header>
        {c.anulado && (
          <p role="alert" className="mt-3 rounded-md border border-error/40 p-2 font-medium text-error">
            ANULADO. {c.motivo_anulacion}
          </p>
        )}
        <dl className="mt-4 grid gap-2 sm:grid-cols-2">
          {c.contribuyente && (
            <div>
              <dt className="text-suave">Recibimos de</dt>
              <dd className="font-medium">{c.contribuyente}</dd>
            </div>
          )}
          {c.documento && (
            <div>
              <dt className="text-suave">DNI o CUIT</dt>
              <dd>{c.documento}</dd>
            </div>
          )}
        </dl>
        <table className="mt-4 w-full">
          <caption className="sr-only">Conceptos cobrados</caption>
          <thead className="border-b border-borde text-left">
            <tr>
              <th scope="col" className="py-1.5">
                Concepto
              </th>
              <th scope="col" className="py-1.5 text-right">
                Importe
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-borde">
            {c.lineas.map((x) => (
              <tr key={`${x.concepto_id}-${x.detalle}-${x.importe}`}>
                <td className="py-1.5">
                  {x.concepto}
                  {x.detalle && <span className="block text-xs text-suave">{x.detalle}</span>}
                </td>
                <td className="py-1.5 text-right whitespace-nowrap">{pesos(x.importe)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t border-tinta">
            <tr>
              <th scope="row" className="py-1.5 text-left">
                Total
              </th>
              <td className="py-1.5 text-right text-base font-semibold whitespace-nowrap">{pesos(c.importe)}</td>
            </tr>
          </tfoot>
        </table>
        <p className="mt-4">
          {c.medio === 'efectivo' || c.medio === 'cheque'
            ? `Pagado en ${c.medio_etiqueta.toLowerCase()}`
            : c.medio === 'tarjeta'
              ? 'Pagado con tarjeta'
              : 'Pagado por transferencia'}
          {c.medio_detalle && ` (${c.medio_detalle})`}.
        </p>
        <p className="mt-6 text-xs text-suave">
          Cobró {c.creado_por}, {fechaHora(c.creado_en)}.
        </p>
      </article>
    </div>
  );
}
