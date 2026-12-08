import type { Metadata } from 'next';

import { CLASE_CAMPO } from '@/components/Modal';
import { porGrupo } from '@/lib/bancos';
import { type CuentaDiarioApi, type MayorApi, ladoSaldo, periodo, sinSigno } from '@/lib/diario';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Imprimir } from '../../tesoreria/Imprimir';
import { Error, FiltroPeriodo, SinAcceso } from '../Filtros';
import { accesoDiario, leer } from '../datos-diario';

export const metadata: Metadata = { title: 'Libro mayor' };

function Saldo({ valor }: { valor: string }) {
  const lado = ladoSaldo(valor);
  return (
    <>
      {pesos(sinSigno(valor))}
      {lado && <span className="ml-1 text-xs text-suave">({lado === 'deudor' ? 'D' : 'A'})</span>}
    </>
  );
}

export default async function LibroMayor({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const acceso = await accesoDiario();
  if (!acceso.ok || !acceso.datos.ve) return <SinAcceso acceso={acceso} />;
  const q = await searchParams;
  const { desde, hasta } = periodo(acceso.datos.hoy, q.desde, q.hasta);
  const cuentas = await leer<CuentaDiarioApi[]>('/api/v1/contabilidad/diario/cuentas', 'No pudimos cargar las cuentas.');
  const elegida = q.cuenta ?? '';
  const mayor = elegida
    ? await leer<MayorApi>(
        `/api/v1/contabilidad/mayor?cuenta=${encodeURIComponent(elegida)}&desde=${desde}&hasta=${hasta}`,
        'No pudimos armar el mayor.',
      )
    : null;
  return (
    <section aria-labelledby="t-mayor" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-mayor" className="text-lg font-semibold">
            Libro mayor
          </h2>
          <p className="text-sm text-suave">
            Los movimientos de una cuenta en el período, con el saldo acumulado. Saldo deudor (D) cuando el Debe supera
            al Haber; acreedor (A) al revés. Incluye los asientos anulados y sus contraasientos, que se compensan.
          </p>
        </div>
        {mayor?.ok && <Imprimir />}
      </div>
      {!cuentas.ok ? (
        <Error mensaje={cuentas.mensaje} />
      ) : (
        <FiltroPeriodo desde={desde} hasta={hasta}>
          <div className="min-w-64 flex-1">
            <label htmlFor="f-cuenta" className="block text-sm font-medium">
              Cuenta
            </label>
            <select id="f-cuenta" name="cuenta" defaultValue={elegida} required className={CLASE_CAMPO}>
              <option value="">Elegí la cuenta…</option>
              {porGrupo(cuentas.datos).map(([grupo, cs]) => (
                <optgroup key={grupo} label={grupo}>
                  {cs.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.codigo} {c.nombre}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </div>
        </FiltroPeriodo>
      )}
      {mayor === null ? (
        <p className="text-sm text-suave">Elegí una cuenta para ver su mayor.</p>
      ) : !mayor.ok ? (
        <Error mensaje={mayor.mensaje} />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-borde bg-white">
          <p className="px-3 pt-3 font-semibold">
            {mayor.datos.cuenta.codigo} {mayor.datos.cuenta.nombre}
            <span className="ml-2 text-sm font-normal text-suave">
              del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
            </span>
          </p>
          <table className="mt-2 w-full min-w-[44rem] text-sm">
            <thead>
              <tr className="border-b border-borde text-left text-xs text-suave">
                <th className="px-3 py-2 font-medium">Fecha</th>
                <th className="px-3 py-2 font-medium">Asiento</th>
                <th className="px-3 py-2 font-medium">Concepto</th>
                <th className="px-3 py-2 text-right font-medium">Debe</th>
                <th className="px-3 py-2 text-right font-medium">Haber</th>
                <th className="px-3 py-2 text-right font-medium">Saldo</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-b border-borde text-suave">
                <td className="px-3 py-1.5" colSpan={5}>
                  Saldo anterior al {fechaCalendario(desde)}
                </td>
                <td className="px-3 py-1.5 text-right whitespace-nowrap">
                  <Saldo valor={mayor.datos.saldo_anterior} />
                </td>
              </tr>
              {mayor.datos.renglones.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-3 py-3 text-suave">
                    La cuenta no tiene movimientos en el período.
                  </td>
                </tr>
              )}
              {mayor.datos.renglones.map((r, i) => (
                <tr key={`${r.asiento_id}-${i}`} className="border-b border-borde">
                  <td className="px-3 py-1.5 whitespace-nowrap">{fechaCalendario(r.fecha)}</td>
                  <td className="px-3 py-1.5 whitespace-nowrap">
                    {r.numero}
                    {r.anulado && <span className="ml-1 text-xs text-error">anulado</span>}
                  </td>
                  <td className="px-3 py-1.5">
                    {r.concepto}
                    {r.detalle && <span className="block text-xs text-suave">{r.detalle}</span>}
                  </td>
                  <td className="px-3 py-1.5 text-right whitespace-nowrap">{r.debe !== '0.00' ? pesos(r.debe) : ''}</td>
                  <td className="px-3 py-1.5 text-right whitespace-nowrap">{r.haber !== '0.00' ? pesos(r.haber) : ''}</td>
                  <td className="px-3 py-1.5 text-right whitespace-nowrap">
                    <Saldo valor={r.saldo} />
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="font-semibold">
                <td className="px-3 py-2" colSpan={3}>
                  Totales y saldo final
                </td>
                <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(mayor.datos.debe)}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(mayor.datos.haber)}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap">
                  <Saldo valor={mayor.datos.saldo_final} />
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  );
}
