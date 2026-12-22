import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoFecha } from '@/components/CampoFecha';
import { type ParteApi, type PartesApi, fechaValida, primeroDelMes } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { AnularParte, CargarParte, ConfirmarCreditos } from '../FormulariosParte';
import { accesoBancos, accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Parte diario' };

function TarjetaParte({ p, datos }: { p: ParteApi; datos: PartesApi }) {
  const cierra = p.diferencia === '0.00' && !p.aviso;
  const editable = datos.puede_operar && !p.anulado && !p.en_diario;
  return (
    <li className={`rounded-lg border border-borde bg-white p-3 text-sm ${p.anulado ? 'text-suave' : ''}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className={`font-medium ${p.anulado ? 'line-through' : ''}`}>
            {fechaCalendario(p.fecha)} · {p.medio_etiqueta} · {p.cuenta}
          </p>
          {p.detalle && <p className="text-xs text-suave">{p.detalle}</p>}
          {p.anulado && <p className="text-xs">Anulado: {p.motivo_anulacion}</p>}
        </div>
        {editable && (
          <div className="flex flex-wrap gap-2">
            <ConfirmarCreditos parte={p} candidatos={datos.candidatos} />
            <CargarParte hoy={p.fecha} cuentas={datos.cuentas} medios={datos.medios} parte={p} />
            <AnularParte parte={p} />
          </div>
        )}
      </div>
      <dl className="mt-2 grid gap-2 sm:grid-cols-4">
        {p.ramos.map((r) => (
          <div key={r.ramo}>
            <dt className="text-xs text-suave">{r.etiqueta}</dt>
            <dd>{pesos(r.importe)}</dd>
          </div>
        ))}
        <div>
          <dt className="text-xs text-suave">Total del parte</dt>
          <dd className="font-semibold">{pesos(p.total)}</dd>
        </div>
      </dl>
      {!p.anulado && (
        <p className={`mt-2 ${cierra ? 'text-exito' : 'text-amber-900'}`}>
          Confirmado del banco: {pesos(p.confirmado)} ({p.creditos.length}{' '}
          {p.creditos.length === 1 ? 'crédito' : 'créditos'}).{' '}
          {cierra ? 'Cierra con el parte.' : p.aviso}
          {p.en_diario && ` · En el diario: asiento n.º ${p.en_diario}.`}
        </p>
      )}
      {p.creditos.length > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer text-xs text-suave">Ver créditos confirmados y asiento</summary>
          <ul className="mt-1 text-xs">
            {p.creditos.map((c) => (
              <li key={c.id}>
                {fechaCalendario(c.fecha)} · {c.concepto} · {pesos(c.importe)}
                {c.cobrado !== c.importe && ` (bruto ${pesos(c.cobrado)})`}
              </li>
            ))}
          </ul>
          <table className="mt-2 w-full text-xs">
            <caption className="sr-only">Asiento del parte</caption>
            <tbody>
              {p.lineas.map((l, i) => (
                <tr key={i}>
                  <td className={`py-0.5 pr-2 ${l.haber !== '0.00' ? 'pl-6' : ''}`}>
                    {l.cuenta ?? <span className="text-amber-900">Falta vincular: {l.que}</span>}
                  </td>
                  <td className="w-28 text-right">{l.debe !== '0.00' ? pesos(l.debe) : ''}</td>
                  <td className="w-28 text-right">{l.haber !== '0.00' ? pesos(l.haber) : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </li>
  );
}

export default async function ParteDiario({
  searchParams,
}: {
  searchParams: Promise<{ desde?: string; hasta?: string }>;
}) {
  const q = await searchParams;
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
        El parte diario lo consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const caja = await accesoCaja();
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  const desde = fechaValida(q.desde) ?? primeroDelMes(hoy);
  const hasta = fechaValida(q.hasta) ?? hoy;
  const r = await leer<PartesApi>(`/api/v1/bancos/partes?desde=${desde}&hasta=${hasta}`, 'No pudimos cargar los partes.');
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-borde bg-white p-4">
        <h2 className="font-semibold">Parte diario: transferencias y QR</h2>
        <p className="mt-1 text-sm text-suave">
          Cargá del parte de Tesorería lo cobrado por transferencia o QR de cada ramo y después confirmá, uno por uno,
          los créditos del banco que le corresponden (pueden venir divididos, sumados o de otro día). Cuando lo
          confirmado suma lo del parte, el asiento queda listo: Debe el banco por lo que entró (y la comisión si el
          banco acreditó el neto), Haber cada ramo por lo del parte.
        </p>
        <form method="get" className="mt-3 flex flex-wrap items-end gap-2">
          <div>
            <label htmlFor="pd-desde" className="block text-sm font-medium">
              Desde
            </label>
            <CampoFecha
              id="pd-desde"
              name="desde"
              defaultValue={desde}
              required
              className="mt-1 rounded-md border border-borde px-2 py-1.5"
            />
          </div>
          <div>
            <label htmlFor="pd-hasta" className="block text-sm font-medium">
              Hasta
            </label>
            <CampoFecha
              id="pd-hasta"
              name="hasta"
              defaultValue={hasta}
              required
              className="mt-1 rounded-md border border-borde px-2 py-1.5"
            />
          </div>
          <button type="submit" className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white">
            Ver
          </button>
        </form>
      </section>

      {!r.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {r.mensaje}
        </p>
      ) : (
        <>
          {r.datos.faltan.length > 0 && (
            <p role="status" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              Falta vincular la cuenta contable de: {r.datos.faltan.join(', ')}. Se vinculan en{' '}
              <Link href="/tesoreria/configuracion" className="underline">
                Tesorería → Configuración
              </Link>
              .
            </p>
          )}

          {r.datos.pendientes.length > 0 && (
            <section aria-labelledby="pd-pend" className="space-y-2">
              <h3 id="pd-pend" className="font-semibold">
                Partes anteriores que todavía no cierran ({r.datos.pendientes.length})
              </h3>
              <ul className="space-y-2">
                {r.datos.pendientes.map((p) => (
                  <TarjetaParte key={p.id} p={p} datos={r.datos} />
                ))}
              </ul>
            </section>
          )}

          <section aria-labelledby="pd-lista" className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="pd-lista" className="font-semibold">
                Partes del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
              </h3>
              {r.datos.puede_operar && <CargarParte hoy={hoy} cuentas={r.datos.cuentas} medios={r.datos.medios} />}
            </div>
            {r.datos.partes.length === 0 ? (
              <p className="rounded-lg border border-borde bg-white p-3 text-sm text-suave">
                No hay partes cargados en el período.
              </p>
            ) : (
              <ul className="space-y-2">
                {r.datos.partes.map((p) => (
                  <TarjetaParte key={p.id} p={p} datos={r.datos} />
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="pd-sueltos" className="rounded-lg border border-borde bg-white p-4 text-sm">
            <h3 id="pd-sueltos" className="font-semibold">
              Créditos del banco sin confirmar en ningún parte ({r.datos.candidatos.length})
            </h3>
            <p className="mt-1 text-suave">
              Transferencias recibidas, créditos del banco y recaudaciones por canal desde dos meses antes del período,
              sin asiento en el diario. Los que no son de un parte siguen con su propio asiento en el libro banco.
            </p>
            {r.datos.candidatos.length > 0 && (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[36rem]">
                  <caption className="sr-only">Créditos sin confirmar</caption>
                  <thead className="bg-fondo text-left text-xs">
                    <tr>
                      <th scope="col" className="px-2 py-1">
                        Fecha
                      </th>
                      <th scope="col" className="px-2 py-1">
                        Cuenta
                      </th>
                      <th scope="col" className="px-2 py-1">
                        Concepto
                      </th>
                      <th scope="col" className="px-2 py-1 text-right">
                        Importe
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {r.datos.candidatos.map((c) => (
                      <tr key={c.id}>
                        <td className="px-2 py-1 whitespace-nowrap">{fechaCalendario(c.fecha)}</td>
                        <td className="px-2 py-1">{r.datos.cuentas.find((x) => x.id === c.cuenta_id)?.nombre ?? ''}</td>
                        <td className="px-2 py-1">
                          {c.concepto}
                          <span className="block text-xs text-suave">{c.tipo_etiqueta}</span>
                        </td>
                        <td className="px-2 py-1 text-right whitespace-nowrap">{pesos(c.importe)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
