import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';
import { CLASE_ESTADO, type DetalleLiquidacionApi, ETIQUETA_ESTADO, ETIQUETA_OBJETO } from '@/lib/rentas';

import { CodigoBarras } from '@/components/CodigoBarras';

import { Accion } from '../../../presupuesto/Accion';
import { Imprimir } from '../../../tesoreria/Imprimir';
import { anularLiquidacion } from '../../acciones';
import { leer } from '../../datos';

export const metadata: Metadata = { title: 'Liquidación · Rentas' };

/** Una liquidación de aranceles, para imprimir y llevar a la caja. */
export default async function Liquidacion({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const r = await leer<DetalleLiquidacionApi>(
    `/api/v1/rentas/liquidaciones/${encodeURIComponent(id)}`,
    'No pudimos cargar la liquidación.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const l = r.datos;
  const municipio = await datosMunicipio();
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/rentas/liquidaciones" className="text-sm text-marca-700 underline">
          Volver a Liquidaciones
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full border px-2 py-0.5 text-xs ${CLASE_ESTADO[l.estado]}`}>
            {ETIQUETA_ESTADO[l.estado]}
          </span>
          {l.puede_anular && (
            <Accion
              accion={anularLiquidacion}
              ocultos={{ id: l.id }}
              texto="Anular"
              titulo={`Anular la liquidación ${l.numero}`}
              descripcion="Ya no se va a poder cobrar. Queda en la lista como anulada."
              observacion="obligatoria"
              etiquetaObservacion="Motivo"
              textoConfirmar="Anular liquidación"
              variante="peligro"
            />
          )}
          <Imprimir />
        </div>
      </div>
      <article className="mx-auto max-w-2xl rounded-lg border border-borde bg-white p-6 text-sm print:border-0 print:p-0">
        <header className="flex flex-col gap-3 border-b border-borde pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-base font-semibold uppercase">Municipalidad{municipio ? ` de ${municipio.nombre}` : ''}</p>
            <p>Rentas · Liquidación de aranceles</p>
          </div>
          <div className="rounded-md border border-borde px-4 py-2 text-right">
            <p className="text-xs uppercase text-suave">Liquidación</p>
            <p data-testid="numero" className="text-xl font-semibold">
              {l.numero}
            </p>
            <p>Fecha {fechaCalendario(l.fecha)}</p>
            <p className="font-medium">Vence {fechaCalendario(l.vence_el)}</p>
          </div>
        </header>
        {l.estado === 'anulada' && (
          <p role="alert" className="mt-3 rounded-md border border-error/40 p-2 font-medium text-error">
            ANULADA. {l.motivo_anulacion}
          </p>
        )}
        {l.estado === 'vencida' && (
          <p role="alert" className="mt-3 rounded-md border border-error/40 p-2 font-medium text-error">
            VENCIDA. Hay que hacer otra con los valores del día.
          </p>
        )}
        {l.estado === 'cobrada' && (
          <p className="mt-3 rounded-md border border-green-300 bg-green-50 p-2 font-medium text-green-900">
            PAGADA con el recibo de caja n.º {l.recibo}.
          </p>
        )}
        <dl className="mt-4 grid gap-2 sm:grid-cols-2">
          <div>
            <dt className="text-suave">A nombre de</dt>
            <dd className="font-medium">{l.contribuyente}</dd>
          </div>
          <div>
            <dt className="text-suave">DNI o CUIT</dt>
            <dd>{l.documento}</dd>
          </div>
          {l.objeto !== 'ninguno' && (
            <div>
              <dt className="text-suave">{ETIQUETA_OBJETO[l.objeto]}</dt>
              <dd className="font-medium">{l.objeto_numero}</dd>
            </div>
          )}
          {l.referencia && (
            <div>
              <dt className="text-suave">Referencia</dt>
              <dd>{l.referencia}</dd>
            </div>
          )}
        </dl>
        <table className="mt-4 w-full">
          <caption className="sr-only">Aranceles liquidados</caption>
          <thead className="border-b border-borde text-left">
            <tr>
              <th scope="col" className="py-1.5">
                Arancel
              </th>
              <th scope="col" className="py-1.5 text-right">
                Importe
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-borde">
            {l.lineas.map((x, i) => (
              <tr key={i} className="align-top">
                <td className="py-2">
                  <span className="font-medium">{x.nombre}</span>
                  <span className="block text-xs text-suave">{x.rubro}</span>
                  {x.pasos.map((p, j) => (
                    <span key={j} className="block text-xs text-suave">
                      {p.detalle}
                      {p.articulo && ` (art. ${p.articulo})`}
                      {p.importe !== null && `: ${pesos(p.importe)}`}
                    </span>
                  ))}
                </td>
                <td className="py-2 text-right whitespace-nowrap tabular-nums">{pesos(x.importe)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t border-borde">
            <tr>
              <th scope="row" className="py-2 text-left">
                Total
              </th>
              <td className="py-2 text-right text-lg font-semibold whitespace-nowrap">{pesos(l.importe)}</td>
            </tr>
          </tfoot>
        </table>
        {l.estado === 'pendiente' && (
          <section aria-label="Para pagar" className="mt-4 border-t border-dashed border-borde pt-4 break-inside-avoid">
            <p className="font-medium">
              Se paga en la caja de Tesorería hasta el {fechaCalendario(l.vence_el)}, con el número {l.numero} o este
              código de barras.
            </p>
            <CodigoBarras numeros={l.codigo_barras} />
            <p className="mt-2 text-xs text-suave">Por ahora no se puede pagar en Rapipago, Pago Fácil ni otros lugares.</p>
          </section>
        )}
        <p className="mt-3 text-xs text-suave">
          Con los valores de {l.normas}. Emitida por {l.creada_por} el {fechaHora(l.creada_en)}. No es un comprobante de
          pago.
        </p>
      </article>
    </div>
  );
}
