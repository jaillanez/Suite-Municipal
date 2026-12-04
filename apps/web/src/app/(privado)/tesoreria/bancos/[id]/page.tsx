import type { Metadata } from 'next';
import Link from 'next/link';

import type { LibroApi } from '@/lib/bancos';
import { claseSentido, fechaValida, primeroDelMes } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { parametro, type Parametros } from '../../../expedientes/datos';
import { AnularMovimiento, ImportarLibro, NuevoMovimiento } from '../../FormulariosFondos';
import { Imprimir } from '../../Imprimir';
import { accesoBancos, accesoCaja, leer } from '../../datos';

export const metadata: Metadata = { title: 'Libro banco' };

const ORIGEN: Record<string, string> = {
  pago: 'Tesorería (pago)',
  caja: 'Caja',
  extracto: 'Desde el extracto',
  transferencia: 'Transferencia propia',
  manual: 'Tesorería',
};

export default async function LibroBanco({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Parametros>;
}) {
  const { id } = await params;
  const p = await searchParams;
  const [acceso, caja] = await Promise.all([accesoBancos(), accesoCaja()]);
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  const hasta = fechaValida(parametro(p, 'hasta', 10)) ?? hoy;
  const desde = fechaValida(parametro(p, 'desde', 10)) ?? primeroDelMes(hasta);
  const r = await leer<LibroApi>(
    `/api/v1/bancos/cuentas/${encodeURIComponent(id)}/libro?desde=${desde}&hasta=${hasta}`,
    'No pudimos cargar el libro banco.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const l = r.datos;
  const opera = acceso.ok && acceso.datos.opera && l.activa && l.libro_abierto;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/tesoreria/bancos" className="text-sm text-marca-700 underline">
          Volver a Bancos
        </Link>
        <div className="flex flex-wrap gap-2">
          {opera && <ImportarLibro cuenta={l.cuenta_id} />}
          {opera && acceso.ok && <NuevoMovimiento cuenta={l.cuenta_id} tipos={acceso.datos.tipos_manuales} hoy={hoy} />}
          <Imprimir />
        </div>
      </div>
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4 print:hidden">
        <div>
          <label htmlFor="lb-desde" className="block text-sm font-medium">
            Desde
          </label>
          <input
            id="lb-desde"
            name="desde"
            type="date"
            defaultValue={desde}
            className="mt-1 rounded-md border border-borde bg-white px-3 py-2"
          />
        </div>
        <div>
          <label htmlFor="lb-hasta" className="block text-sm font-medium">
            Hasta
          </label>
          <input
            id="lb-hasta"
            name="hasta"
            type="date"
            defaultValue={hasta}
            className="mt-1 rounded-md border border-borde bg-white px-3 py-2"
          />
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Ver
        </button>
      </form>

      <article className="rounded-lg border border-borde bg-white text-sm print:border-0">
        <header className="flex flex-wrap items-start justify-between gap-3 p-4">
          <div>
            <h2 className="text-lg font-semibold">Libro banco: {l.cuenta}</h2>
            {l.denominacion && <p className="text-suave">{l.denominacion}</p>}
            <p className="text-suave">
              Del {fechaCalendario(l.desde)} al {fechaCalendario(l.hasta)}
            </p>
          </div>
          {l.libro_abierto && (
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-right sm:grid-cols-4">
              {[
                { etiqueta: 'Saldo anterior', valor: pesos(l.saldo_anterior), clase: '' },
                { etiqueta: 'Entró', valor: pesos(l.ingresos), clase: 'text-exito' },
                { etiqueta: 'Salió', valor: pesos(l.egresos), clase: 'text-error' },
                { etiqueta: 'Saldo final', valor: pesos(l.saldo_final), clase: 'font-semibold' },
              ].map((x) => (
                <div key={x.etiqueta}>
                  <dt className="text-xs text-suave">{x.etiqueta}</dt>
                  <dd className={x.clase}>{x.valor}</dd>
                </div>
              ))}
            </dl>
          )}
        </header>
        {!l.libro_abierto ? (
          <p className="p-4 pt-0 text-amber-900">Falta abrir el libro con el saldo inicial (en Bancos).</p>
        ) : l.movimientos.length === 0 ? (
          <p className="p-4 pt-0 text-suave">No hay movimientos en ese período.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <caption className="sr-only">Movimientos del libro banco</caption>
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Fecha
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Concepto
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Comprobante
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Importe
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Saldo
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Banco
                  </th>
                  <th scope="col" className="px-3 py-2 print:hidden">
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {l.movimientos.map((m) => (
                  <tr key={m.id} className={m.anulado ? 'text-suave' : ''}>
                    <td className="px-3 py-2 whitespace-nowrap">{fechaCalendario(m.fecha)}</td>
                    <td className="px-3 py-2">
                      <span className={`block ${m.anulado ? 'line-through' : ''}`}>{m.concepto}</span>
                      <span className="block text-xs text-suave">
                        {m.tipo_etiqueta} · {ORIGEN[m.origen] ?? m.origen}
                        {m.anulado && ` · Anulado: ${m.motivo_anulacion}`}
                      </span>
                    </td>
                    <td className="px-3 py-2">{m.comprobante || '—'}</td>
                    <td
                      className={`px-3 py-2 text-right whitespace-nowrap ${m.anulado ? 'line-through' : claseSentido(m.importe_con_signo)}`}
                    >
                      {pesos(m.importe_con_signo)}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">{m.saldo === null ? '—' : pesos(m.saldo)}</td>
                    <td className="px-3 py-2 text-xs whitespace-nowrap">
                      {m.anulado ? '' : m.conciliado ? 'Conciliado' : 'Pendiente'}
                    </td>
                    <td className="px-3 py-2 text-right print:hidden">
                      {opera && m.anulable && <AnularMovimiento movimiento={m} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </div>
  );
}
