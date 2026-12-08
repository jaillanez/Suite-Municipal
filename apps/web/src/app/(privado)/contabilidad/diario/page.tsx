import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { type DiarioApi, periodo } from '@/lib/diario';
import { pesos } from '@/lib/presupuesto';

import { Imprimir } from '../../tesoreria/Imprimir';
import { Error, FiltroPeriodo, SinAcceso } from '../Filtros';
import { accesoDiario, leer } from '../datos-diario';
import { AnularAsiento } from './AnularAsiento';

export const metadata: Metadata = { title: 'Libro diario' };

export default async function LibroDiario({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const acceso = await accesoDiario();
  if (!acceso.ok || !acceso.datos.ve) return <SinAcceso acceso={acceso} />;
  const { registra, hoy } = acceso.datos;
  const q = await searchParams;
  const { desde, hasta } = periodo(hoy, q.desde, q.hasta);
  const r = await leer<DiarioApi>(
    `/api/v1/contabilidad/asientos?desde=${desde}&hasta=${hasta}`,
    'No pudimos cargar el libro diario.',
  );
  return (
    <section aria-labelledby="t-diario" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-diario" className="text-lg font-semibold">
            Libro diario
          </h2>
          <p className="text-sm text-suave">
            Asientos por partida doble, numerados por ejercicio (año calendario). Un asiento no se modifica ni se borra:
            se anula con un contraasiento. Del {fechaCalendario(desde)} al {fechaCalendario(hasta)}.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 print:hidden">
          {registra && (
            <>
              <Link
                href="/contabilidad/diario/nuevo"
                className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white"
              >
                Nuevo asiento
              </Link>
              <Link href="/contabilidad/desde-tesoreria" className="rounded-md border border-borde px-3 py-1.5 text-sm">
                Pasar asientos de Tesorería
              </Link>
            </>
          )}
          <Imprimir />
        </div>
      </div>
      <FiltroPeriodo desde={desde} hasta={hasta} />
      {!r.ok ? (
        <Error mensaje={r.mensaje} />
      ) : r.datos.asientos.length === 0 ? (
        <p className="rounded-lg border border-borde bg-white p-4 text-sm">
          No hay asientos en este período.
          {registra ? ' Podés cargar uno a mano o pasar los propuestos de Tesorería.' : ''}
        </p>
      ) : (
        <>
          {r.datos.recortado && (
            <p className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              Se muestran los primeros {r.datos.asientos.length} asientos: elegí un período más corto para ver el resto.
            </p>
          )}
          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            <table className="w-full min-w-[40rem] text-sm">
              <thead>
                <tr className="border-b border-borde text-left text-xs text-suave">
                  <th className="px-3 py-2 font-medium">Cuenta</th>
                  <th className="px-3 py-2 text-right font-medium">Debe</th>
                  <th className="px-3 py-2 text-right font-medium">Haber</th>
                </tr>
              </thead>
              {r.datos.asientos.map((a) => {
                const numero = `${a.numero}/${a.ejercicio}`;
                return (
                  <tbody key={a.id} className="border-b border-borde">
                    <tr className={a.anulado ? 'bg-fondo' : ''}>
                      <th colSpan={3} scope="rowgroup" className="px-3 pt-3 pb-1 text-left font-normal">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <span className="font-semibold">
                              Asiento n.º {numero} · {fechaCalendario(a.fecha)}
                            </span>
                            <span className="ml-2 text-xs text-suave">{a.origen_etiqueta}</span>
                            <p>{a.concepto}</p>
                            <p className="text-xs text-suave">
                              Registró {a.creado_por} el {fechaHora(a.creado_en)}
                              {a.anula_numero && ` · anula el asiento n.º ${a.anula_numero}`}
                            </p>
                            {a.anulado && (
                              <p className="text-xs text-error">
                                Anulado por el contraasiento n.º {a.anulado_por_numero}
                                {a.anulado_por && ` (${a.anulado_por}`}
                                {a.anulado_en && `, ${fechaHora(a.anulado_en)})`}: {a.motivo_anulacion}
                              </p>
                            )}
                          </div>
                          {registra && !a.anulado && a.origen !== 'contraasiento' && (
                            <AnularAsiento id={a.id} numero={numero} />
                          )}
                        </div>
                      </th>
                    </tr>
                    {a.lineas.map((l, i) => (
                      <tr key={i}>
                        <td className={`px-3 py-0.5 ${l.haber !== '0.00' ? 'pl-10' : ''}`}>
                          {l.cuenta}
                          {l.detalle && <span className="block text-xs text-suave">{l.detalle}</span>}
                        </td>
                        <td className="px-3 py-0.5 text-right whitespace-nowrap">{l.debe !== '0.00' ? pesos(l.debe) : ''}</td>
                        <td className="px-3 py-0.5 text-right whitespace-nowrap">
                          {l.haber !== '0.00' ? pesos(l.haber) : ''}
                        </td>
                      </tr>
                    ))}
                    <tr>
                      <td className="pb-2" colSpan={3} />
                    </tr>
                  </tbody>
                );
              })}
              <tfoot>
                <tr className="font-semibold">
                  <td className="px-3 py-2">Totales del período ({r.datos.asientos.length} asientos)</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(r.datos.debe)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(r.datos.haber)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
