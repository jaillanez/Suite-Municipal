import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  consultaInforme,
  diasLegibles,
  FILTROS_INFORME,
  type FiltrosInforme,
  type InformeDemorasApi,
} from '@/lib/compras';
import { nombreOficina } from '@/lib/expedientes';

import { parametro, type Parametros } from '../../../expedientes/datos';
import { accesoCompras, oficinas } from '../../datos';
import { Filtros, Informes, Problema, Vacio } from '../Partes';

export const metadata: Metadata = { title: 'Demoras en compras' };

type Caso = InformeDemorasApi['pasos'][number]['peor'];

export default async function InformeDemoras({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoCompras();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const p = await searchParams;
  const filtros: FiltrosInforme = {};
  for (const f of FILTROS_INFORME) if (f !== 'rubro') filtros[f] = parametro(p, f, 40);
  const todas = await oficinas();
  let d: InformeDemorasApi | null = null;
  let error = '';
  try {
    d = await llamarApi<InformeDemorasApi>(`/api/v1/compras/informes/demoras${consultaInforme(filtros)}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el informe.';
  }
  const mayor = Math.max(0, ...(d?.pasos.map((x) => Number(x.demora?.promedio ?? 0)) ?? []));

  return (
    <div className="space-y-5">
      <Informes actual="demoras" filtros={filtros} />
      <Filtros
        filtros={filtros}
        desde={d?.desde ?? filtros.desde ?? ''}
        hasta={d?.hasta ?? filtros.hasta ?? ''}
        oficinas={todas}
      />
      {error && <Problema mensaje={error} />}
      {d && (
        <section aria-labelledby="t-demoras">
          <h2 id="t-demoras" className="font-semibold">
            Cuánto tarda cada paso
          </h2>
          <p className="mt-1 mb-3 text-sm">
            {d.compras === 1 ? '1 compra pedida' : `${d.compras} compras pedidas`} en esas fechas.
            {d.total &&
              ` Del pedido al primer pago, ${diasLegibles(d.total.promedio)} en promedio (${
                d.total.cantidad === 1 ? '1 compra pagada' : `${d.total.cantidad} compras pagadas`
              }).`}
          </p>
          {d.compras === 0 ? (
            <Vacio>No hay compras confirmadas en esas fechas.</Vacio>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-borde bg-white">
              <table className="w-full text-sm">
                <caption className="sr-only">Días que tarda cada paso y compras que lo esperan hoy</caption>
                <thead className="bg-fondo text-left">
                  <tr>
                    <th scope="col" className="px-3 py-2">
                      Paso
                    </th>
                    <th scope="col" className="px-3 py-2">
                      Promedio
                    </th>
                    <th scope="col" className="px-3 py-2">
                      La que más tardó
                    </th>
                    <th scope="col" className="px-3 py-2">
                      Esperando hoy
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {d.pasos.map((x) => {
                    const promedio = Number(x.demora?.promedio ?? 0);
                    const lento = mayor > 0 && promedio === mayor;
                    return (
                      <tr key={x.paso}>
                        <th scope="row" className="px-3 py-2 text-left font-normal">
                          <span className="block font-medium">{x.etiqueta}</span>
                          <span className="block text-xs text-suave">{nombreOficina(todas, x.oficina)}</span>
                        </th>
                        <td className="min-w-40 px-3 py-2">
                          {x.demora ? (
                            <>
                              <span className={lento ? 'font-semibold text-amber-900' : ''}>
                                {diasLegibles(x.demora.promedio)}
                                {lento && ' · el más lento'}
                              </span>
                              <span aria-hidden className="mt-1 block h-1.5 rounded bg-fondo">
                                <span
                                  className={`block h-1.5 rounded ${lento ? 'bg-amber-400' : 'bg-marca-600'}`}
                                  style={{ width: `${mayor > 0 ? (promedio / mayor) * 100 : 0}%` }}
                                />
                              </span>
                            </>
                          ) : (
                            <span className="text-suave">Sin datos</span>
                          )}
                        </td>
                        <td className="px-3 py-2">
                          <Compra caso={x.peor} />
                        </td>
                        <td className="px-3 py-2">
                          {x.esperando === 0 ? (
                            <span className="text-suave">Ninguna</span>
                          ) : (
                            <>
                              {x.esperando === 1 ? '1 compra' : `${x.esperando} compras`}
                              <span className="block text-xs text-suave">
                                La que más espera: <Compra caso={x.espera_mayor} />
                              </span>
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-3 text-xs text-suave">
            Son días corridos desde que se terminó el paso anterior, así que incluyen el tiempo de los pases. Si una compra
            se entrega en partes, cuenta la primera. Ves las compras de los expedientes que pasaron por tu oficina.
          </p>
        </section>
      )}
    </div>
  );
}

function Compra({ caso }: { caso: Caso }) {
  if (!caso) return <span className="text-suave">—</span>;
  return (
    <>
      <Link href={`/compras/pedidos/${caso.pedido_id}`} className="text-marca-700 underline">
        Pedido n.º {caso.pedido}
      </Link>
      , {diasLegibles(caso.dias)}
    </>
  );
}
