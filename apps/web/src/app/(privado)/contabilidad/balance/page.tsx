import type { Metadata } from 'next';
import Link from 'next/link';

import { porGrupo } from '@/lib/bancos';
import { type BalanceApi, periodo } from '@/lib/diario';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Imprimir } from '../../tesoreria/Imprimir';
import { Error, FiltroPeriodo, SinAcceso } from '../Filtros';
import { accesoDiario, leer } from '../datos-diario';

export const metadata: Metadata = { title: 'Balance de sumas y saldos' };

const celda = (v: string) => (v !== '0.00' ? pesos(v) : '');

export default async function Balance({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const acceso = await accesoDiario();
  if (!acceso.ok || !acceso.datos.ve) return <SinAcceso acceso={acceso} />;
  const q = await searchParams;
  const { desde, hasta } = periodo(acceso.datos.hoy, q.desde, q.hasta);
  const r = await leer<BalanceApi>(
    `/api/v1/contabilidad/balance?desde=${desde}&hasta=${hasta}`,
    'No pudimos armar el balance.',
  );
  return (
    <section aria-labelledby="t-balance" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-balance" className="text-lg font-semibold">
            Balance de sumas y saldos
          </h2>
          <p className="text-sm text-suave">
            Para cada cuenta con movimientos en el período: lo que suma al Debe y al Haber, y su saldo. Si el diario
            está bien, los totales del Debe y del Haber son iguales, y también los de los saldos.
          </p>
        </div>
        {r.ok && <Imprimir />}
      </div>
      <FiltroPeriodo desde={desde} hasta={hasta} />
      {!r.ok ? (
        <Error mensaje={r.mensaje} />
      ) : r.datos.renglones.length === 0 ? (
        <p className="rounded-lg border border-borde bg-white p-4 text-sm">No hay asientos en este período.</p>
      ) : (
        <>
          <p
            role="status"
            className={`rounded-md border p-3 text-sm ${
              r.datos.cuadra ? 'border-green-300 bg-green-50 text-green-900' : 'border-red-300 bg-red-50 text-red-900'
            }`}
          >
            {r.datos.cuadra
              ? `Cuadra: Debe y Haber suman ${pesos(r.datos.debe)}.`
              : 'No cuadra: revisá el diario y avisá a soporte (un asiento registrado siempre balancea).'}
          </p>
          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            <p className="px-3 pt-3 text-sm text-suave">
              Del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
            </p>
            <table className="mt-2 w-full min-w-[48rem] text-sm">
              <thead>
                <tr className="border-b border-borde text-left text-xs text-suave">
                  <th className="px-3 py-2 font-medium">Cuenta</th>
                  <th className="px-3 py-2 text-right font-medium">Debe</th>
                  <th className="px-3 py-2 text-right font-medium">Haber</th>
                  <th className="px-3 py-2 text-right font-medium">Saldo deudor</th>
                  <th className="px-3 py-2 text-right font-medium">Saldo acreedor</th>
                </tr>
              </thead>
              {porGrupo(r.datos.renglones).map(([grupo, filas]) => (
                <tbody key={grupo} className="border-b border-borde">
                  <tr>
                    <th colSpan={5} scope="rowgroup" className="px-3 pt-3 pb-1 text-left text-xs font-semibold text-suave">
                      {grupo}
                    </th>
                  </tr>
                  {filas.map((f) => (
                    <tr key={f.id}>
                      <td className="px-3 py-1">
                        <Link
                          href={`/contabilidad/mayor?cuenta=${encodeURIComponent(f.id)}&desde=${desde}&hasta=${hasta}`}
                          className="hover:underline"
                        >
                          <span className="font-mono text-xs">{f.codigo}</span> {f.nombre}
                        </Link>
                      </td>
                      <td className="px-3 py-1 text-right whitespace-nowrap">{celda(f.debe)}</td>
                      <td className="px-3 py-1 text-right whitespace-nowrap">{celda(f.haber)}</td>
                      <td className="px-3 py-1 text-right whitespace-nowrap">{celda(f.saldo_deudor)}</td>
                      <td className="px-3 py-1 text-right whitespace-nowrap">{celda(f.saldo_acreedor)}</td>
                    </tr>
                  ))}
                </tbody>
              ))}
              <tfoot>
                <tr className="font-semibold">
                  <td className="px-3 py-2">Totales</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(r.datos.debe)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(r.datos.haber)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(r.datos.saldo_deudor)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(r.datos.saldo_acreedor)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
