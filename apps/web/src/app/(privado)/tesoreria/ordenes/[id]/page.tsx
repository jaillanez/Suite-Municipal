import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';
import type { DocumentoOrdenApi } from '@/lib/tesoreria';

import { Imprimir } from '../../Imprimir';

export const metadata: Metadata = { title: 'Orden de pago' };

/** La orden de pago como el papel del expediente, para imprimir y firmar. */
export default async function OrdenParaImprimir({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  let d: DocumentoOrdenApi;
  try {
    d = await llamarApi<DocumentoOrdenApi>(`/api/v1/tesoreria/ordenes/${encodeURIComponent(id)}`);
  } catch (e) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {e instanceof ErrorApi ? e.message : 'No pudimos cargar la orden de pago.'}
      </p>
    );
  }
  const municipio = await datosMunicipio();
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href={`/compras/pedidos/${d.pedido_id}`} className="text-sm text-marca-700 underline">
          Volver al pedido
        </Link>
        <Imprimir />
      </div>
      <article className="rounded-lg border border-borde bg-white p-6 text-sm print:border-0 print:p-0">
        <header className="flex flex-col gap-3 border-b border-borde pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-base font-semibold uppercase">
              Municipalidad{municipio ? ` de ${municipio.nombre}` : ''}
            </p>
            <h2 className="text-lg font-semibold">Afectación presupuestaria: orden de pago</h2>
            <p>Año {d.anio}</p>
          </div>
          <div className="rounded-md border border-borde px-4 py-2 text-right">
            <p className="text-xs uppercase text-suave">Orden de pago</p>
            <p className="text-xl font-semibold">N.º {d.numero}</p>
            <p>Fecha {fechaCalendario(d.fecha)}</p>
          </div>
        </header>
        {d.anulada && (
          <p role="alert" className="mt-3 rounded-md border border-error/40 p-2 font-medium text-error">
            ANULADA. {d.motivo_anulacion}
          </p>
        )}
        <dl className="mt-4 grid gap-2 sm:grid-cols-4">
          <div>
            <dt className="text-suave">Expediente</dt>
            <dd className="font-medium">{d.expediente}</dd>
          </div>
          <div>
            <dt className="text-suave">Preventiva n.º</dt>
            <dd className="font-medium">{d.preventiva}</dd>
          </div>
          <div>
            <dt className="text-suave">Compromiso n.º</dt>
            <dd className="font-medium">{d.compromiso}</dd>
          </div>
          <div>
            <dt className="text-suave">Decreto n.º</dt>
            <dd className="font-medium">{d.decreto}</dd>
          </div>
        </dl>
        <p className="mt-4">
          Por intermedio de Tesorería, páguese a los beneficiarios la cantidad de pesos{' '}
          <strong>{d.importe_letras}</strong> ({pesos(d.importe)}).
        </p>
        <p className="mt-2">
          De conformidad con lo dispuesto por el decreto n.º {d.decreto}. El gasto que demande la presente orden de pago
          se imputará a las partidas presupuestarias que figuran en el expediente ({d.asunto}).
        </p>
        {d.vencimiento && <p className="mt-2">Fecha de vencimiento de la obligación: {fechaCalendario(d.vencimiento)}</p>}
        <div className="mt-4 overflow-x-auto">
          <table className="w-full border border-borde text-sm">
            <caption className="sr-only">Beneficiarios</caption>
            <thead className="bg-fondo text-left">
              <tr>
                <th scope="col" className="border border-borde px-2 py-1">
                  Proveedor
                </th>
                <th scope="col" className="border border-borde px-2 py-1">
                  CUIT
                </th>
                <th scope="col" className="border border-borde px-2 py-1">
                  Factura
                </th>
                <th scope="col" className="border border-borde px-2 py-1">
                  Observaciones
                </th>
                <th scope="col" className="border border-borde px-2 py-1 text-right">
                  Importe
                </th>
              </tr>
            </thead>
            <tbody>
              {d.lineas.map((l) => (
                <tr key={`${l.cuit}-${l.factura}`}>
                  <td className="border border-borde px-2 py-1">{l.proveedor_nombre}</td>
                  <td className="border border-borde px-2 py-1 whitespace-nowrap">{l.cuit}</td>
                  <td className="border border-borde px-2 py-1 whitespace-nowrap">{l.factura}</td>
                  <td className="border border-borde px-2 py-1 uppercase">{l.medio_etiqueta}</td>
                  <td className="border border-borde px-2 py-1 text-right whitespace-nowrap">{pesos(l.importe)}</td>
                </tr>
              ))}
              <tr>
                <td colSpan={4} className="border border-borde px-2 py-1 text-right font-medium">
                  Total
                </td>
                <td className="border border-borde px-2 py-1 text-right font-semibold whitespace-nowrap">
                  {pesos(d.importe)}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div className="mt-16 grid gap-10 text-center text-xs sm:grid-cols-3">
          {['Contador / Subcontador', 'Secretario de Hacienda / Director de Finanzas', 'Intendente / Secretario de Hacienda'].map(
            (firma) => (
              <p key={firma} className="border-t border-tinta pt-1">
                {firma}
              </p>
            ),
          )}
        </div>
        <p className="mt-6 text-xs text-suave">Confeccionó: {d.creada_por}</p>
      </article>
    </div>
  );
}
