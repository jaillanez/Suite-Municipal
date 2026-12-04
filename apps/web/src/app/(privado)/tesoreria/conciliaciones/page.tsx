import type { Metadata } from 'next';
import Link from 'next/link';

import type { CuentaBancoApi, ExtractoBreveApi } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { NuevaConciliacion } from '../FormulariosFondos';
import { accesoBancos, accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Conciliaciones bancarias' };

export default async function Conciliaciones() {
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
      ) : lista.datos.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">Todavía no hay conciliaciones.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-borde bg-white">
          <table className="w-full text-sm">
            <caption className="sr-only">Conciliaciones, las abiertas primero</caption>
            <thead className="bg-fondo text-left">
              <tr>
                <th scope="col" className="px-3 py-2">
                  Cuenta
                </th>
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
              {lista.datos.map((e) => (
                <tr key={e.id}>
                  <td className="px-3 py-2">
                    <Link href={`/tesoreria/conciliaciones/${e.id}`} className="text-marca-700 underline">
                      {e.cuenta}
                    </Link>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {fechaCalendario(e.desde)} al {fechaCalendario(e.hasta)}
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(e.saldo_final)}</td>
                  <td className="px-3 py-2 text-right">
                    {e.renglones}
                    {e.sueltos > 0 && <span className="block text-xs text-amber-900">{e.sueltos} sin conciliar</span>}
                  </td>
                  <td className="px-3 py-2">
                    {e.cerrado ? (
                      <span className="rounded-full bg-green-50 px-2 py-0.5 text-xs text-exito">Cerrada</span>
                    ) : (
                      <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs text-amber-900">En curso</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
