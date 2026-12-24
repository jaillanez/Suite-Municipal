import type { Metadata } from 'next';
import Link from 'next/link';

import type { CuentaBancoApi, CuentaConciliaciones, ExtractoBreveApi } from '@/lib/bancos';
import { bancoElegido, nombrePeriodo, porBanco } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { parametro, type Parametros } from '../../expedientes/datos';
import { NuevaConciliacion } from '../FormulariosFondos';
import { accesoBancos, accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Conciliaciones bancarias' };

function Tabla({ titulo, lista }: { titulo: string; lista: ExtractoBreveApi[] }) {
  return (
    <div className="overflow-x-auto rounded-md border border-borde">
      <table className="w-full text-sm">
        <caption className="sr-only">{titulo}</caption>
        <thead className="bg-fondo text-left">
          <tr>
            <th scope="col" className="px-3 py-2">
              Período
            </th>
            <th scope="col" className="px-3 py-2 text-right">
              Saldo final del extracto
            </th>
            <th scope="col" className="px-3 py-2 text-right">
              Renglones
            </th>
            <th scope="col" className="px-3 py-2">
              Estado
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-borde">
          {lista.map((e) => {
            const nombre = nombrePeriodo(e.desde, e.hasta);
            const fechas = `${fechaCalendario(e.desde)} al ${fechaCalendario(e.hasta)}`;
            return (
              <tr key={e.id}>
                <td className="px-3 py-2">
                  <Link
                    href={`/tesoreria/conciliaciones/${e.id}`}
                    className="inline-block text-marca-700 underline first-letter:uppercase"
                  >
                    {nombre}
                  </Link>
                  {nombre !== fechas && <span className="block text-xs text-suave">{fechas}</span>}
                </td>
                <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(e.saldo_final)}</td>
                <td className="px-3 py-2 text-right">
                  {e.renglones}
                  {e.sueltos > 0 && <span className="block text-xs text-amber-900">{e.sueltos} sin conciliar</span>}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  {e.cerrado ? (
                    <span className="rounded-full bg-green-50 px-2 py-0.5 text-xs text-exito">Cerrada</span>
                  ) : (
                    <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs text-amber-900">En curso</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Cuenta({ c }: { c: CuentaConciliaciones }) {
  return (
    <section aria-label={c.nombre} className="space-y-2">
      <h3 className="font-semibold">
        {c.nombre}
        {c.denominacion && <span className="font-normal text-suave"> · {c.denominacion}</span>}
      </h3>
      {c.abiertas.length > 0 ? (
        <Tabla titulo={`En curso de ${c.nombre}`} lista={c.abiertas} />
      ) : (
        <p className="text-sm text-suave">No tiene conciliaciones en curso.</p>
      )}
      {c.cerradas.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm text-marca-700">Cerradas ({c.cerradas.length})</summary>
          <div className="mt-2">
            <Tabla titulo={`Cerradas de ${c.nombre}`} lista={c.cerradas} />
          </div>
        </details>
      )}
    </section>
  );
}

export default async function Conciliaciones({ searchParams }: { searchParams: Promise<Parametros> }) {
  const p = await searchParams;
  const acceso = await accesoBancos();
  if (!acceso.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {acceso.mensaje}
      </p>
    );
  }
  if (!acceso.datos.ve) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Las conciliaciones las consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const [lista, cuentas, caja] = await Promise.all([
    leer<ExtractoBreveApi[]>('/api/v1/bancos/conciliaciones', 'No pudimos cargar las conciliaciones.'),
    leer<CuentaBancoApi[]>('/api/v1/bancos/cuentas', 'No pudimos cargar las cuentas.'),
    accesoCaja(),
  ]);
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  const bancos = porBanco(cuentas.ok ? cuentas.datos : [], lista.ok ? lista.datos : []);
  const elegido = bancoElegido(bancos, { banco: parametro(p, 'banco', 200), cuenta: parametro(p, 'cuenta', 40) });
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold">Conciliaciones bancarias</h2>
          {acceso.datos.opera && cuentas.ok && <NuevaConciliacion cuentas={cuentas.datos} hoy={hoy} />}
        </div>
        <p className="mt-1 text-sm text-suave">
          Se compara el libro banco con el extracto que manda el banco, cuenta por cuenta y período por período. Los
          extractos hoy llegan por correo: se cargan los saldos y se pegan o suben sus renglones.
        </p>
        {cuentas.ok && cuentas.datos.some((c) => !c.libro_abierto) && (
          <p className="mt-2 text-xs text-amber-900">
            Las cuentas sin saldo inicial no se pueden conciliar: abrí su libro en{' '}
            <Link href="/tesoreria/bancos" className="underline">
              Bancos
            </Link>
            .
          </p>
        )}
      </section>
      {!lista.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {lista.mensaje}
        </p>
      ) : !cuentas.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {cuentas.mensaje}
        </p>
      ) : !elegido ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">Todavía no hay conciliaciones.</p>
      ) : (
        <div>
          <nav aria-label="Bancos" className="flex flex-wrap items-end gap-1 border-b border-borde">
            {bancos.map((b) => (
              <Link
                key={b.clave}
                href={`/tesoreria/conciliaciones?banco=${b.clave}`}
                aria-current={b.clave === elegido.clave ? 'page' : undefined}
                className={`-mb-px rounded-t-md border px-4 py-2 text-sm ${
                  b.clave === elegido.clave
                    ? 'border-borde border-b-white bg-white font-semibold text-marca-700'
                    : 'border-transparent text-suave hover:text-marca-700'
                }`}
              >
                {b.banco} ({b.enCurso} en curso)
              </Link>
            ))}
          </nav>
          <div className="space-y-6 rounded-b-lg border border-t-0 border-borde bg-white p-4">
            {elegido.cuentas.map((c) => (
              <Cuenta key={c.id} c={c} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
