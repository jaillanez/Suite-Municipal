import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  consultaInforme,
  FILTROS_INFORME,
  type FiltrosInforme,
  type InformeGastoApi,
  type RenglonGastoApi,
  type RubroApi,
} from '@/lib/compras';
import { pesos } from '@/lib/presupuesto';

import { parametro, type Parametros } from '../../expedientes/datos';
import { accesoCompras, oficinas } from '../datos';
import { Filtros, Informes, Problema, Vacio } from './Partes';

export const metadata: Metadata = { title: 'Gasto en compras' };

const VISTAS = [
  { por: 'proveedor', etiqueta: 'Por proveedor', columna: 'Proveedor' },
  { por: 'rubro', etiqueta: 'Por rubro', columna: 'Rubro' },
  { por: 'oficina', etiqueta: 'Por oficina', columna: 'Oficina que pide' },
  { por: 'mes', etiqueta: 'Por mes', columna: 'Mes' },
] as const;

export default async function InformeGasto({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoCompras();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const p = await searchParams;
  const filtros: FiltrosInforme = {};
  for (const f of FILTROS_INFORME) filtros[f] = parametro(p, f, 40);
  const vista = VISTAS.find((v) => v.por === parametro(p, 'por', 12)) ?? VISTAS[0];
  const [todas, rubros] = await Promise.all([
    oficinas(),
    llamarApi<RubroApi[]>('/api/v1/compras/rubros').catch(() => []),
  ]);
  let g: InformeGastoApi | null = null;
  let error = '';
  try {
    g = await llamarApi<InformeGastoApi>(`/api/v1/compras/informes/gasto${consultaInforme(filtros)}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el informe.';
  }
  const filas: RenglonGastoApi[] = g ? g[`por_${vista.por}`] : [];

  return (
    <div className="space-y-5">
      <Informes actual="gasto" filtros={filtros} />
      <Filtros
        filtros={filtros}
        desde={g?.desde ?? filtros.desde ?? ''}
        hasta={g?.hasta ?? filtros.hasta ?? ''}
        oficinas={todas}
        rubros={rubros}
        ocultos={{ por: vista.por }}
      />
      {error && <Problema mensaje={error} />}
      {g && (
        <section aria-labelledby="t-gasto">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h2 id="t-gasto" className="font-semibold">
              Gasto {vista.etiqueta.toLowerCase()}
            </h2>
            <nav aria-label="Agrupar" className="flex flex-wrap gap-2">
              {VISTAS.map((v) => (
                <Link
                  key={v.por}
                  href={`/compras/informes${consultaInforme(filtros, { por: v.por })}`}
                  aria-current={v.por === vista.por ? 'true' : undefined}
                  className={`rounded-full border px-3 py-1 text-sm ${
                    v.por === vista.por ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
                  }`}
                >
                  {v.etiqueta}
                </Link>
              ))}
            </nav>
          </div>
          {filas.length === 0 ? (
            <Vacio>No hay órdenes de compra, facturas ni pagos en esas fechas.</Vacio>
          ) : (
            <>
              <div className="overflow-x-auto rounded-lg border border-borde bg-white">
                <table className="w-full text-sm">
                  <caption className="sr-only">Gasto {vista.etiqueta.toLowerCase()}</caption>
                  <thead className="bg-fondo text-left">
                    <tr>
                      <th scope="col" className="px-3 py-2">
                        {vista.columna}
                      </th>
                      {['Compras', 'Ordenado', 'Facturado', 'Pagado'].map((t) => (
                        <th key={t} scope="col" className="px-3 py-2 text-right">
                          {t}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {filas.map((r) => (
                      <tr key={r.clave}>
                        <th scope="row" className="px-3 py-2 text-left font-normal">
                          {vista.por === 'proveedor' ? (
                            <Link href={`/compras/informes/proveedores/${r.clave}`} className="text-marca-700 underline">
                              {r.nombre}
                            </Link>
                          ) : (
                            r.nombre
                          )}
                        </th>
                        <Importes r={r} />
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className="bg-fondo font-medium">
                    <tr>
                      <th scope="row" className="px-3 py-2 text-left">
                        Total
                      </th>
                      <Importes r={g.total} />
                    </tr>
                  </tfoot>
                </table>
              </div>
              <a
                href={`/compras/informes/excel${consultaInforme(filtros)}`}
                className="mt-3 inline-block rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
              >
                Descargar en Excel
              </a>
            </>
          )}
          <p className="mt-3 text-xs text-suave">
            Cada importe cuenta en su fecha: la de la orden de compra, la de la factura y la del pago. El pagado incluye
            las retenciones. No cuenta lo anulado, y de una orden cerrada solo cuenta lo que se entregó. Ves las compras de
            los expedientes que pasaron por tu oficina.
          </p>
        </section>
      )}
    </div>
  );
}

function Importes({ r }: { r: RenglonGastoApi }) {
  return (
    <>
      <td className="px-3 py-2 text-right">{r.compras}</td>
      {[r.ordenado, r.facturado, r.pagado].map((v, i) => (
        <td key={i} className="px-3 py-2 text-right whitespace-nowrap">
          {pesos(v)}
        </td>
      ))}
    </>
  );
}
