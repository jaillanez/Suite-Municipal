import type { Metadata } from 'next';
import Link from 'next/link';

import { CodigoBarras } from '@/components/CodigoBarras';
import { type BoletaApi, MARCA_BOLETA } from '@/lib/antenas';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../../../presupuesto/Accion';
import { Imprimir } from '../../../tesoreria/Imprimir';
import { anularBoleta } from '../../acciones';
import { ANTENAS, leer } from '../../datos';
import { ErrorDeCarga, Estado } from '../../Partes';

export const metadata: Metadata = { title: 'Boleta · Antenas' };

/** La boleta de pago, para imprimir o guardar en PDF y llevar a la caja. */
export default async function Boleta({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [r, municipio] = await Promise.all([
    leer<BoletaApi>(`${ANTENAS}/boletas/${encodeURIComponent(id)}`, 'No pudimos cargar la boleta.'),
    datosMunicipio(),
  ]);
  if (!r.ok) return <ErrorDeCarga mensaje={r.mensaje} />;
  const b = r.datos;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href={`/antenas/contribuyentes/${b.titular.id}?ver=boletas`} className="text-sm text-marca-700 underline">
          Volver al contribuyente
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <Estado marca={MARCA_BOLETA[b.estado]} />
          {b.puede_anular && (
            <Accion
              accion={anularBoleta}
              ocultos={{ id: b.id }}
              texto="Anular"
              titulo={`Anular la boleta ${b.numero}`}
              descripcion="Ya no se va a poder cobrar. Lo que se debía queda para hacer otra."
              observacion="obligatoria"
              etiquetaObservacion="Motivo"
              variante="peligro"
            />
          )}
          <Imprimir />
        </div>
      </div>
      <article className="mx-auto max-w-2xl rounded-lg border border-borde bg-white p-5 text-sm print:border-0 print:p-0">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-borde pb-3">
          <div>
            <p className="text-base font-semibold uppercase">Municipalidad{municipio ? ` de ${municipio.nombre}` : ''}</p>
            <p>Antenas · Boleta de pago</p>
          </div>
          <div className="sm:text-right">
            <p data-testid="numero" className="text-lg font-semibold">
              {b.numero}
            </p>
            <p>Fecha {fechaCalendario(b.fecha)}</p>
            <p className="font-medium">Vence {fechaCalendario(b.vence_el)}</p>
          </div>
        </header>
        {b.estado === 'anulada' && (
          <p role="alert" className="mt-3 rounded-md border border-error/40 p-2 font-medium text-error">
            ANULADA. {b.motivo_anulacion}
          </p>
        )}
        {b.estado === 'vencida' && (
          <p role="alert" className="mt-3 rounded-md border border-error/40 p-2 font-medium text-error">
            VENCIDA. Hay que emitir otra.
          </p>
        )}
        {b.estado === 'cobrada' && (
          <p className="mt-3 rounded-md border border-green-300 bg-green-50 p-2 font-medium text-green-900">
            PAGADA con el recibo de caja n.º {b.recibo}.
          </p>
        )}
        <dl className="mt-3 grid gap-2 sm:grid-cols-2">
          <div>
            <dt className="text-suave">Contribuyente</dt>
            <dd className="font-medium">{b.titular.nombre}</dd>
            <dd>CUIT {b.titular.cuit}</dd>
            {b.titular.domicilio && <dd>{b.titular.domicilio}</dd>}
          </div>
          <div>
            <dt className="text-suave">Corresponde a</dt>
            <dd>{b.referencia}</dd>
            {b.nomenclatura && <dd>Nomenclatura catastral {b.nomenclatura}</dd>}
          </div>
        </dl>
        <table className="mt-3 w-full">
          <caption className="sr-only">Detalle de la boleta</caption>
          <thead className="border-b border-borde text-left">
            <tr>
              <th className="py-1.5">Concepto</th>
              <th className="py-1.5 text-right">Importe</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-borde">
            {b.lineas.map((x, i) => (
              <tr key={i} className="align-top">
                <td className="py-1.5">
                  {x.nombre}
                  <span className="block text-xs text-suave">
                    {x.pasos.map((p) => `${p.detalle}${p.articulo ? ` (art. ${p.articulo})` : ''}`).join(' · ')}
                  </span>
                </td>
                <td className="py-1.5 pl-3 text-right whitespace-nowrap tabular-nums">{pesos(x.importe)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t border-borde">
            <tr>
              <th scope="row" className="py-1.5 text-left">
                Total
              </th>
              <td className="py-1.5 text-right text-lg font-semibold whitespace-nowrap">{pesos(b.importe)}</td>
            </tr>
          </tfoot>
        </table>
        {b.estado === 'pendiente' && (
          <section aria-label="Para pagar" className="mt-3 break-inside-avoid border-t border-dashed border-borde pt-3">
            <p className="font-medium">
              Se paga en la caja de Tesorería hasta el {fechaCalendario(b.vence_el)}, con este código de barras o el número{' '}
              {b.numero}.
            </p>
            <CodigoBarras numeros={b.codigo_barras} />
          </section>
        )}
        <p className="mt-3 text-xs text-suave">
          {b.normas && `Con los valores de ${b.normas}. `}Emitida por {b.creada_por} el {fechaHora(b.creada_en)}. No es un comprobante
          de pago.
        </p>
      </article>
    </div>
  );
}
