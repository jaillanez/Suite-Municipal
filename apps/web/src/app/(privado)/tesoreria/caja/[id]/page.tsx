import type { Metadata } from 'next';
import Link from 'next/link';

import type { CuentaBancoApi, ItemCajaApi, JornadaApi } from '@/lib/bancos';
import { claseSentido, sumar } from '@/lib/bancos';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';

import { AnularCobro, AnularDeposito, CerrarCaja, Cobrar, Depositar } from '../../FormulariosFondos';
import { Imprimir } from '../../Imprimir';
import { leer } from '../../datos';

export const metadata: Metadata = { title: 'Caja del día' };

function Dato({ etiqueta, valor, fuerte = false }: { etiqueta: string; valor: React.ReactNode; fuerte?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 py-1">
      <dt className="text-suave">{etiqueta}</dt>
      <dd className={`text-right whitespace-nowrap ${fuerte ? 'font-semibold' : ''}`}>{valor}</dd>
    </div>
  );
}

/** Un día de caja: cobros, depósitos y arqueo. Cerrado, es el parte diario para imprimir. */
export default async function DiaDeCaja({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const j = await leer<JornadaApi>(`/api/v1/caja/dias/${encodeURIComponent(id)}`, 'No pudimos cargar la caja.');
  if (!j.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {j.mensaje}
      </p>
    );
  }
  const d = j.datos;
  const [conceptos, posnets, cuentas, municipio] = await Promise.all([
    d.puede_operar
      ? leer<ItemCajaApi[]>('/api/v1/caja/configuracion/conceptos', '')
      : Promise.resolve({ ok: true as const, datos: [] }),
    d.puede_operar
      ? leer<ItemCajaApi[]>('/api/v1/caja/configuracion/posnets', '')
      : Promise.resolve({ ok: true as const, datos: [] }),
    d.puede_operar
      ? leer<CuentaBancoApi[]>('/api/v1/bancos/cuentas', '')
      : Promise.resolve({ ok: true as const, datos: [] }),
    datosMunicipio(),
  ]);
  const vigentes = d.cobros.filter((c) => !c.anulado);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/tesoreria/caja" className="text-sm text-marca-700 underline">
          Volver a Caja
        </Link>
        <div className="flex flex-wrap gap-2">
          {d.puede_operar && (
            <>
              <Cobrar
                dia={d.id}
                conceptos={conceptos.ok ? conceptos.datos : []}
                posnets={posnets.ok ? posnets.datos : []}
                cuentas={cuentas.ok ? cuentas.datos : []}
              />
              <Depositar jornada={d} cuentas={cuentas.ok ? cuentas.datos : []} />
              <CerrarCaja jornada={d} />
            </>
          )}
          {d.cerrada && <Imprimir />}
        </div>
      </div>

      <article className="space-y-5 rounded-lg border border-borde bg-white p-5 text-sm print:border-0 print:p-0">
        <header className="flex flex-col gap-2 border-b border-borde pb-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-base font-semibold uppercase">
              Municipalidad{municipio ? ` de ${municipio.nombre}` : ''} · Tesorería
            </p>
            <h2 className="text-lg font-semibold">{d.cerrada ? 'Parte diario de caja' : 'Caja abierta'}</h2>
            <p>
              {d.caja} · {fechaCalendario(d.fecha)}
            </p>
          </div>
          <div className="text-xs text-suave sm:text-right">
            <p>
              Abrió {d.abierta_por}, {fechaHora(d.abierta_en)}
            </p>
            {d.cerrada_por && d.cerrada_en && (
              <p>
                Cerró {d.cerrada_por}, {fechaHora(d.cerrada_en)}
              </p>
            )}
          </div>
        </header>

        <div className="grid gap-5 md:grid-cols-2">
          <section aria-labelledby="t-arqueo">
            <h3 id="t-arqueo" className="font-semibold">
              Efectivo
            </h3>
            <dl className="mt-2 divide-y divide-borde">
              <Dato etiqueta="Apertura" valor={pesos(d.arqueo.fondo_inicial)} />
              <Dato etiqueta="+ Cobros en efectivo" valor={pesos(d.arqueo.cobrado_efectivo)} />
              <Dato etiqueta="− Depositado en el banco" valor={pesos(d.arqueo.depositado_efectivo)} />
              <Dato etiqueta="Tiene que haber" valor={pesos(d.arqueo.esperado)} fuerte />
              {d.arqueo.contado !== null && <Dato etiqueta="Contado al cerrar" valor={pesos(d.arqueo.contado)} fuerte />}
              {d.arqueo.diferencia !== null && (
                <Dato
                  etiqueta="Diferencia"
                  valor={
                    Number(d.arqueo.diferencia) === 0 ? (
                      'Sin diferencia'
                    ) : (
                      <span className={claseSentido(d.arqueo.diferencia)}>
                        {Number(d.arqueo.diferencia) > 0 ? 'Sobrante ' : 'Faltante '}
                        {pesos(d.arqueo.diferencia.replace('-', ''))}
                      </span>
                    )
                  }
                />
              )}
            </dl>
            {d.motivo_fondo && <p className="mt-2 text-xs text-suave">Motivo del efectivo de apertura: {d.motivo_fondo}</p>}
            {d.motivo_diferencia && <p className="mt-2 text-xs text-suave">Motivo de la diferencia: {d.motivo_diferencia}</p>}
          </section>
          <section aria-labelledby="t-totales">
            <h3 id="t-totales" className="font-semibold">
              Cobrado en el día
            </h3>
            <dl className="mt-2 divide-y divide-borde">
              {d.por_concepto.map((x) => (
                <Dato key={x.concepto} etiqueta={x.concepto} valor={pesos(x.importe)} />
              ))}
              <Dato etiqueta="En efectivo" valor={pesos(d.arqueo.cobrado_efectivo)} />
              <Dato etiqueta="Con tarjeta" valor={pesos(d.cobrado_tarjeta)} />
              <Dato etiqueta="Por transferencia" valor={pesos(d.cobrado_transferencia)} />
              <Dato etiqueta="En cheques" valor={pesos(d.cobrado_cheques)} />
              <Dato etiqueta={`Total (${vigentes.length} recibo(s))`} valor={pesos(d.cobrado_total)} fuerte />
            </dl>
          </section>
        </div>

        <section aria-labelledby="t-cobros">
          <h3 id="t-cobros" className="font-semibold">
            Recibos
          </h3>
          {d.cobros.length === 0 ? (
            <p className="mt-2 text-suave">Todavía no hay cobros.</p>
          ) : (
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[40rem] print:min-w-0">
                <caption className="sr-only">Recibos del día</caption>
                <thead className="bg-fondo text-left">
                  <tr>
                    <th scope="col" className="px-2 py-1.5">
                      Recibo
                    </th>
                    <th scope="col" className="px-2 py-1.5">
                      Quién pagó
                    </th>
                    <th scope="col" className="px-2 py-1.5">
                      Conceptos
                    </th>
                    <th scope="col" className="px-2 py-1.5">
                      Medio
                    </th>
                    <th scope="col" className="px-2 py-1.5 text-right">
                      Importe
                    </th>
                    <th scope="col" className="px-2 py-1.5 print:hidden">
                      <span className="sr-only">Acciones</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {d.cobros.map((c) => (
                    <tr key={c.id} className={c.anulado ? 'text-suave line-through' : ''}>
                      <td className="px-2 py-1.5 whitespace-nowrap">
                        <Link href={`/tesoreria/caja/recibos/${c.id}`} className="text-marca-700 underline print:no-underline">
                          {c.recibo}
                        </Link>
                      </td>
                      <td className="px-2 py-1.5">
                        {c.contribuyente || <span className="text-suave">—</span>}
                        {c.documento && <span className="block text-xs text-suave">{c.documento}</span>}
                      </td>
                      <td className="px-2 py-1.5">
                        {c.lineas.map((x) => (
                          <span key={`${x.concepto_id}-${x.detalle}-${x.importe}`} className="block">
                            {x.concepto}
                            {x.detalle ? ` (${x.detalle})` : ''}: <span className="whitespace-nowrap">{pesos(x.importe)}</span>
                          </span>
                        ))}
                      </td>
                      <td className="px-2 py-1.5">
                        {c.medio_etiqueta}
                        {c.medio_detalle && (
                          <span className="block text-xs text-suave">
                            {c.medio_detalle}
                            {c.medio === 'cheque' && c.depositado ? ' · depositado' : ''}
                          </span>
                        )}
                      </td>
                      <td className="px-2 py-1.5 text-right whitespace-nowrap">{pesos(c.importe)}</td>
                      <td className="px-2 py-1.5 text-right no-underline print:hidden">
                        {c.anulado ? (
                          <span className="text-xs no-underline">Anulado: {c.motivo_anulacion}</span>
                        ) : (
                          d.puede_operar &&
                          !c.depositado && <AnularCobro dia={d.id} recibo={c.recibo} id={c.id} />
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section aria-labelledby="t-depositos">
          <h3 id="t-depositos" className="font-semibold">
            Depósitos en el banco
          </h3>
          {d.depositos.length === 0 ? (
            <p className="mt-2 text-suave">Sin depósitos.</p>
          ) : (
            <ul className="mt-2 divide-y divide-borde rounded-md border border-borde">
              {d.depositos.map((x) => (
                <li
                  key={x.id}
                  className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2 ${x.anulado ? 'text-suave' : ''}`}
                >
                  <span>
                    <span className={`block ${x.anulado ? 'line-through' : ''}`}>
                      {x.cuenta} · boleta {x.comprobante}: {pesos(x.importe)}
                    </span>
                    <span className="block text-xs text-suave">
                      Efectivo {pesos(x.efectivo)} · cheques {pesos(x.cheques)} · {x.creado_por}
                      {x.anulado && ` · Anulado: ${x.motivo_anulacion}`}
                    </span>
                  </span>
                  {d.puede_operar && !x.anulado && (
                    <span className="print:hidden">
                      <AnularDeposito dia={d.id} id={x.id} texto={`${x.cuenta}, boleta ${x.comprobante}, ${pesos(x.importe)}`} />
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
          {d.cartera.length > 0 && (
            <p className="mt-2 text-xs text-suave">
              Cheques en la caja sin depositar: {d.cartera.length} por{' '}
              {pesos(sumar(d.cartera.map((c) => c.importe)))}
              .
            </p>
          )}
        </section>

      </article>
    </div>
  );
}
