import type { Metadata } from 'next';
import Link from 'next/link';

import type { EstadoCajaApi, HistorialCajaApi } from '@/lib/bancos';
import { claseSentido } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { AbrirCaja } from '../FormulariosFondos';
import { accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Caja' };

export default async function Caja() {
  const acceso = await accesoCaja();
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
        La caja la consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const { opera, administra } = acceso.datos;
  const [cajas, dias] = await Promise.all([
    leer<EstadoCajaApi[]>('/api/v1/caja/cajas', 'No pudimos cargar las cajas.'),
    leer<HistorialCajaApi[]>('/api/v1/caja/dias', 'No pudimos cargar los días de caja.'),
  ]);
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-cajas" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-cajas" className="font-semibold">
          Cajas
        </h2>
        <p className="mt-1 text-sm text-suave">
          Cobro de tasas y otros conceptos en Tesorería: se abre cada día, se cobra con recibo, se deposita en el banco y
          se cierra con el arqueo del efectivo. Los cobros por transferencia se registran en Bancos.
        </p>
        {!cajas.ok ? (
          <p role="alert" className="mt-3 text-sm text-error">
            {cajas.mensaje}
          </p>
        ) : cajas.datos.length === 0 ? (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            Todavía no hay cajas.{' '}
            {administra ? (
              <>
                Cargalas en{' '}
                <Link href="/tesoreria/configuracion" className="underline">
                  Tesorería → Configuración
                </Link>
                , junto con los conceptos que se cobran.
              </>
            ) : (
              'Las carga Tesorería en su configuración.'
            )}
          </p>
        ) : (
          <ul className="mt-3 grid gap-3 sm:grid-cols-2">
            {cajas.datos
              .filter((c) => c.activa || c.abierta)
              .map((c) => (
                <li key={c.id} className="rounded-md border border-borde p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-medium">{c.nombre}</p>
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs ${
                        c.abierta ? 'bg-green-50 text-exito' : 'bg-fondo text-suave'
                      }`}
                    >
                      {c.abierta ? `Abierta desde el ${fechaCalendario(c.abierta.fecha)}` : 'Cerrada'}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-suave">
                    {c.ultima_cerrada
                      ? `Último cierre: ${fechaCalendario(c.ultima_cerrada.fecha)}, quedaron ${pesos(c.ultima_cerrada.efectivo_contado)} en efectivo.`
                      : 'Todavía no se cerró nunca.'}
                    {c.cheques_en_cartera > 0 && ` Cheques sin depositar: ${c.cheques_en_cartera}.`}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {c.abierta ? (
                      <Link
                        href={`/tesoreria/caja/${c.abierta.id}`}
                        className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white"
                      >
                        {opera ? 'Cobrar y cerrar' : 'Ver la caja abierta'}
                      </Link>
                    ) : (
                      opera &&
                      c.activa && (
                        <AbrirCaja caja={c} sugerido={c.ultima_cerrada?.efectivo_contado ?? null} />
                      )
                    )}
                  </div>
                </li>
              ))}
          </ul>
        )}
        {!opera && (
          <p className="mt-3 text-xs text-suave">Abren, cobran y cierran los integrantes de la oficina de Tesorería.</p>
        )}
      </section>

      <section aria-labelledby="t-dias" className="rounded-lg border border-borde bg-white">
        <h2 id="t-dias" className="p-4 pb-0 font-semibold">
          Días de caja
        </h2>
        {!dias.ok ? (
          <p role="alert" className="p-4 text-sm text-error">
            {dias.mensaje}
          </p>
        ) : dias.datos.length === 0 ? (
          <p className="p-4 text-sm text-suave">Todavía no se abrió ninguna caja.</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Días de caja, del más nuevo al más viejo</caption>
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Fecha
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Caja
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Cobros
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Cobrado
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Diferencia de arqueo
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Estado
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {dias.datos.map((d) => (
                  <tr key={d.id}>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <Link href={`/tesoreria/caja/${d.id}`} className="text-marca-700 underline">
                        {fechaCalendario(d.fecha)}
                      </Link>
                    </td>
                    <td className="px-3 py-2">{d.caja}</td>
                    <td className="px-3 py-2 text-right">{d.cobros}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(d.cobrado)}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      {d.diferencia === null ? (
                        '—'
                      ) : Number(d.diferencia) === 0 ? (
                        'Sin diferencia'
                      ) : (
                        <span className={claseSentido(d.diferencia)}>{pesos(d.diferencia)}</span>
                      )}
                    </td>
                    <td className="px-3 py-2">{d.cerrada ? 'Cerrada' : 'Abierta'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
