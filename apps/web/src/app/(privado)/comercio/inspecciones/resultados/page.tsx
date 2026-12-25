import type { Metadata } from 'next';

import { API_COMERCIO, type ResultadosApi, fechaDeConsulta } from '@/lib/comercio';
import { fechaCalendario } from '@/lib/fechas';

import { accesoHabilitaciones, leer } from '../../../habilitaciones/datos';
import { CAJA, Vacio } from '../../../rentas/contribuyentes/Listas';
import { Problema } from '../../../rentas/contribuyentes/Problema';
import { FiltroFechas } from '../FiltroFechas';
import { ListaRutas } from '../ListaRutas';

export const metadata: Metadata = { title: 'Resultados de inspecciones · Comercio' };

const NUMERO = 'px-3 py-2 text-right';

export default async function Resultados({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { hoy } = acceso.datos;
  const consulta = await searchParams;
  const desde = fechaDeConsulta(consulta.desde, `${hoy.slice(0, 8)}01`);
  const hasta = fechaDeConsulta(consulta.hasta, hoy);
  const r = await leer<ResultadosApi>(
    `${API_COMERCIO}/rutas/resultados?${new URLSearchParams({ desde, hasta })}`,
    'No pudimos cargar los resultados.',
  );
  return (
    <div className="space-y-5 text-sm">
      <FiltroFechas desde={desde} hasta={hasta} />
      {!r.ok ? (
        <Problema mensaje={r.mensaje} />
      ) : r.datos.rutas.length === 0 ? (
        <section className={CAJA}>
          <Vacio>No hubo rutas en esas fechas.</Vacio>
        </section>
      ) : (
        <>
          <section aria-labelledby="t-paradas" className={CAJA}>
            <h2 id="t-paradas" className="text-base font-semibold">
              Se hicieron {r.datos.marcadas} de {r.datos.paradas} paradas
            </h2>
            <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5">
              {r.datos.por_resultado.map((x) => (
                <div key={x.estado}>
                  <dt className="text-suave">{x.etiqueta}</dt>
                  <dd className="text-xl font-semibold">{x.cantidad}</dd>
                </div>
              ))}
            </dl>
          </section>
          {r.datos.repetidas.length > 0 && (
            <section aria-labelledby="t-repetidas" className={CAJA}>
              <h2 id="t-repetidas" className="mb-2 text-base font-semibold">
                Visitados el mismo día por más de un inspector
              </h2>
              <ul className="divide-y divide-borde">
                {r.datos.repetidas.map((x) => (
                  <li key={`${x.comercio}-${x.fecha}`} className="flex flex-wrap justify-between gap-3 py-2">
                    <span className="font-medium">{x.comercio}</span>
                    <span>
                      {fechaCalendario(x.fecha)}, {x.inspectores} inspectores
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {r.datos.inspectores.length > 0 && (
            <section aria-labelledby="t-inspectores" className="overflow-x-auto rounded-lg border border-borde bg-white">
              <h2 id="t-inspectores" className="sr-only">
                Por inspector
              </h2>
              <table className="w-full">
                <thead className="bg-fondo text-left text-suave">
                  <tr>
                    <th className="px-3 py-2 font-medium">Inspector</th>
                    <th className={`${NUMERO} font-medium`}>Rutas</th>
                    <th className={`${NUMERO} font-medium`}>Cerradas</th>
                    <th className={`${NUMERO} font-medium`}>Paradas</th>
                    <th className={`${NUMERO} font-medium`}>Hechas</th>
                    <th className={`${NUMERO} font-medium`}>Visitadas</th>
                  </tr>
                </thead>
                <tbody>
                  {r.datos.inspectores.map((i) => (
                    <tr key={i.nombre} className="border-t border-borde">
                      <td className="px-3 py-2 font-medium">{i.nombre}</td>
                      {[i.rutas, i.cerradas, i.paradas, i.marcadas, i.visitadas].map((n, k) => (
                        <td key={k} className={NUMERO}>
                          {n}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
          <section aria-labelledby="t-rutas" className={CAJA}>
            <h2 id="t-rutas" className="mb-3 text-base font-semibold">
              Rutas
            </h2>
            <ListaRutas rutas={r.datos.rutas} />
          </section>
        </>
      )}
    </div>
  );
}
