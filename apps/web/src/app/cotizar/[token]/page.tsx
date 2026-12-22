import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { ErrorApi, llamarApi } from '@/lib/api';
import { cantidadLegible, type CotizacionPublicaApi } from '@/lib/compras';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';

import { Responder } from './Formulario';

export const metadata: Metadata = {
  title: 'Pedido de cotización',
  referrer: 'no-referrer',
  robots: { index: false },
};
export const dynamic = 'force-dynamic';

function situacion(p: CotizacionPublicaApi): string | null {
  if (p.cargado_por_compras) return 'La oficina de Compras ya cargó tu presupuesto. Si hay que corregirlo, avisales.';
  if (p.presentado_en) {
    return `Recibimos tu presupuesto el ${fechaHora(p.presentado_en)}. ${
      p.abierta ? 'Los precios están cerrados hasta que venza el plazo: por eso no se muestran acá.' : ''
    }`;
  }
  if (p.no_cotiza) return `Avisaste que no vas a cotizar.${p.abierta ? ' Si cambiaste de idea, todavía podés.' : ''}`;
  return p.abierta ? null : 'El plazo para mandar presupuestos ya venció.';
}

export default async function Cotizar({ params }: { params: Promise<{ token: string }> }) {
  const [{ token }, municipio] = await Promise.all([params, datosMunicipio()]);
  let pedido: CotizacionPublicaApi | null = null;
  let error = '';
  try {
    pedido = await llamarApi<CotizacionPublicaApi>(
      `/api/v1/publico/cotizaciones/${encodeURIComponent(token)}`,
      {},
      false,
    );
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el pedido. Intentá de nuevo en unos minutos.';
  }
  const aviso = pedido && situacion(pedido);
  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8">
        {!pedido ? (
          <>
            <h1 className="text-2xl font-semibold text-marca-900">Pedido de cotización</h1>
            <p role="alert" className="mt-6 rounded-md border border-borde bg-white p-4 text-error">
              {error}
            </p>
          </>
        ) : (
          <>
            <h1 className="text-2xl font-semibold text-marca-900">Pedido de cotización n.º {pedido.numero}</h1>
            <p className="mt-1">Para {pedido.proveedor}</p>
            <section aria-label="Datos del pedido" className="mt-6 rounded-lg border border-borde bg-white p-4 sm:p-5">
              <p>
                {pedido.abierta ? 'Recibimos presupuestos hasta el ' : 'El plazo venció el '}
                <strong>{fechaHora(pedido.cierre_en)}</strong> (hora de San Juan).
              </p>
              <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
                {pedido.lugar_entrega && (
                  <div>
                    <dt className="text-suave">Lugar de entrega</dt>
                    <dd>{pedido.lugar_entrega}</dd>
                  </div>
                )}
                {pedido.fecha_necesaria && (
                  <div>
                    <dt className="text-suave">Se necesita para el</dt>
                    <dd>{fechaCalendario(pedido.fecha_necesaria)}</dd>
                  </div>
                )}
                {pedido.condiciones && (
                  <div className="sm:col-span-2">
                    <dt className="text-suave">Condiciones</dt>
                    <dd className="whitespace-pre-line">{pedido.condiciones}</dd>
                  </div>
                )}
              </dl>
              {pedido.pliegos.length > 0 && (
                <div className="mt-3 text-sm">
                  <h2 className="font-semibold">Pliego: leelo antes de cotizar</h2>
                  <ul className="mt-1 space-y-1">
                    {pedido.pliegos.map((p) => (
                      <li key={p.id}>
                        <a
                          href={`/cotizar/${encodeURIComponent(token)}/pliegos/${p.id}`}
                          target="_blank"
                          rel="noreferrer"
                          className="text-marca-700 underline"
                        >
                          {p.descripcion}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <h2 className="mt-4 text-sm font-semibold">Qué se pide</h2>
              <ol className="mt-1 divide-y divide-borde text-sm">
                {pedido.items.map((i) => (
                  <li key={i.id} className="flex justify-between gap-3 py-2">
                    <span>
                      {i.orden}. {i.descripcion}
                    </span>
                    <span className="text-right">
                      {cantidadLegible(i.cantidad)} {i.unidad}
                    </span>
                  </li>
                ))}
              </ol>
            </section>
            {aviso && <p className="mt-4 rounded-md border border-borde bg-white p-4 text-sm">{aviso}</p>}
            {pedido.abierta && !pedido.cargado_por_compras && <Responder token={token} pedido={pedido} />}
          </>
        )}
      </main>
    </div>
  );
}
