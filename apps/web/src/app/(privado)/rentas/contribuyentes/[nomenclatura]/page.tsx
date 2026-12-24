import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import { type CuotaApi, type FichaInmuebleApi, type PlanApi, porAnio } from '@/lib/rentas';

import { accesoRentas, leer } from '../../datos';
import { Impagas } from '../Impagas';

export const metadata: Metadata = { title: 'Inmueble · Rentas' };

const CAJA = 'rounded-lg border border-borde bg-white p-4';

export default async function Inmueble({ params }: { params: Promise<{ nomenclatura: string }> }) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_contribuyentes) return null;
  const { nomenclatura } = await params;
  const r = await leer<FichaInmuebleApi>(
    `/api/v1/rentas/contribuyentes/inmuebles/${encodeURIComponent(nomenclatura)}`,
    'No pudimos cargar el inmueble.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const { inmueble: i, planes, cuotas, cuenta_al } = r.datos;
  const plan = planes[0];
  const datos: [string, string | undefined][] = [
    ['Nomenclatura', r.datos.nomenclatura],
    ['Domicilio', i?.domicilio ?? plan?.domicilio],
    ['Barrio', i?.barrio],
    ['Parcela', i?.parcela],
    ['Alta', i?.alta ? fechaCalendario(i.alta) : undefined],
    ['Baja', i?.baja ? fechaCalendario(i.baja) : undefined],
  ];
  const al = i?.al ?? plan?.al;
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-titular" className={CAJA}>
        <h2 id="t-titular" className="text-lg font-semibold">
          {i?.titular || plan?.titular || 'Sin titular'}
        </h2>
        <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {datos.map(
            ([etiqueta, valor]) =>
              valor && (
                <div key={etiqueta}>
                  <dt className="text-suave">{etiqueta}</dt>
                  <dd>{valor}</dd>
                </div>
              ),
          )}
        </dl>
        <p className="mt-3 text-xs text-suave">
          {al && `Datos al ${fechaCalendario(al)}.`} {!i && 'Salen del plan de pago: el inmueble no está en los padrones subidos.'}
        </p>
        <Link
          href={`/rentas/liquidaciones?q=${r.datos.nomenclatura}`}
          prefetch={false}
          className="mt-2 inline-block text-sm text-marca-700 underline"
        >
          Ver las liquidaciones de aranceles de este inmueble en 1908
        </Link>
      </section>
      <section aria-labelledby="t-planes" className={CAJA}>
        <h2 id="t-planes" className="font-semibold">
          Planes de pago
        </h2>
        {planes.length === 0 ? (
          <p className="mt-2 text-sm">No figura en los informes de planes subidos.</p>
        ) : (
          <>
            <ul className="mt-2 divide-y divide-borde text-sm">
              {planes.map((p) => (
                <Plan key={p.numero} plan={p} />
              ))}
            </ul>
            <p className="mt-3 text-xs text-suave">
              El informe de planes dice cuántas cuotas están impagas, pero no cuáles son ni sus importes.
            </p>
          </>
        )}
      </section>
      <section aria-labelledby="t-cuenta" className={CAJA}>
        <h2 id="t-cuenta" className="font-semibold">
          Cuenta corriente
        </h2>
        {cuenta_al === null ? (
          <div className="mt-2 space-y-2 text-sm">
            <p>Falta subir la cuenta corriente de este inmueble. Por eso no se ve el detalle de sus cuotas.</p>
            <p>
              Es el informe «vista completa» de la cuenta corriente, del sistema actual de Rentas, para la nomenclatura{' '}
              {r.datos.nomenclatura}.{' '}
              {acceso.datos.opera ? (
                <>
                  Se sube en{' '}
                  <Link href="/rentas/contribuyentes/informes" className="text-marca-700 underline">
                    Informes subidos
                  </Link>
                  .
                </>
              ) : (
                'Lo sube la oficina de Rentas.'
              )}
            </p>
          </div>
        ) : (
          <Cuenta cuotas={cuotas} al={cuenta_al} />
        )}
      </section>
    </div>
  );
}

function Plan({ plan: p }: { plan: PlanApi }) {
  const contacto = [p.documento && `DNI o CUIT ${p.documento}`, p.telefono && `Tel. ${p.telefono}`, p.correo].filter(Boolean);
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">
          Plan {p.numero}, de {p.cuotas} cuotas
        </span>
        <Impagas n={p.impagas} />
      </p>
      <p>
        Lo firmó {p.suscriptor || 'alguien sin nombre cargado'}
        {p.emitido_el && ` el ${fechaCalendario(p.emitido_el)}`}
      </p>
      {contacto.length > 0 && <p className="break-words text-suave">{contacto.join(' · ')}</p>}
      <p className="text-xs text-suave">Dato al {fechaCalendario(p.al)}</p>
    </li>
  );
}

function Cuenta({ cuotas, al }: { cuotas: CuotaApi[]; al: string }) {
  const sinPago = cuotas.filter((c) => !c.pagada_el).length;
  return (
    <>
      <p className="mt-1 text-sm">
        {cuotas.length} cuotas al {fechaCalendario(al)}.{' '}
        {sinPago === 0
          ? 'Todas tienen fecha de pago.'
          : sinPago === 1
            ? 'Hay 1 sin fecha de pago.'
            : `Hay ${sinPago} sin fecha de pago.`}
      </p>
      <div className="mt-3 divide-y divide-borde border-y border-borde text-sm">
        {porAnio(cuotas).map((a, n) => (
          <details key={a.anio} open={n === 0 || a.sinPago > 0}>
            <summary className="cursor-pointer py-2">
              <span className="font-medium">{a.anio}</span>{' '}
              <span className={a.sinPago ? 'text-error' : 'text-suave'}>
                {a.cuotas.length} cuotas{a.sinPago > 0 && `, ${a.sinPago} sin fecha de pago`}
              </span>
            </summary>
            <div className="mb-3 overflow-x-auto">
              <table className="w-full">
                <caption className="sr-only">Cuotas de {a.anio}</caption>
                <thead className="bg-fondo text-left text-suave">
                  <tr>
                    <th className="px-3 py-1.5 font-medium">Cuota</th>
                    <th className="px-3 py-1.5 text-right font-medium">Importe</th>
                    <th className="px-3 py-1.5 text-right font-medium">Bonificación</th>
                    <th className="px-3 py-1.5 font-medium">Vence</th>
                    <th className="px-3 py-1.5 font-medium">Pagada</th>
                  </tr>
                </thead>
                <tbody>
                  {a.cuotas.map((c) => (
                    <tr key={c.cuota} className="border-t border-borde">
                      <td className="px-3 py-1.5">{c.cuota}</td>
                      <td className="px-3 py-1.5 text-right whitespace-nowrap tabular-nums">{pesos(c.importe)}</td>
                      <td className="px-3 py-1.5 text-right whitespace-nowrap tabular-nums">
                        {Number(c.bonificacion) > 0 ? pesos(c.bonificacion) : ''}
                      </td>
                      <td className="px-3 py-1.5">{c.vence_el && fechaCalendario(c.vence_el)}</td>
                      <td className={`px-3 py-1.5 ${c.pagada_el ? '' : 'text-error'}`}>
                        {c.pagada_el ? fechaCalendario(c.pagada_el) : 'Sin fecha de pago'}
                        {c.plan && <span className="block text-xs text-suave">En el plan {c.plan}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ))}
      </div>
    </>
  );
}
