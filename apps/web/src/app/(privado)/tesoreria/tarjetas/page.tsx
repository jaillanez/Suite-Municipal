import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoFecha } from '@/components/CampoFecha';
import { type LiquidacionTarjetaApi, type TarjetasApi, fechaValida, primeroDelMes, sumar } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import {
  AnularCobroTarjeta,
  AnularLiquidacion,
  CargarCobro,
  CargarLiquidacion,
  VincularLiquidacion,
} from '../FormulariosTarjetas';
import { accesoBancos, accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Tarjetas' };

const TH = 'px-2 py-1';
const TD = 'px-2 py-1 align-top';
const NUM = 'px-2 py-1 text-right whitespace-nowrap align-top';

function TablaLiquidaciones({
  titulo,
  filas,
  datos,
}: {
  titulo: string;
  filas: LiquidacionTarjetaApi[];
  datos: TarjetasApi;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[56rem] text-sm">
        <caption className="sr-only">{titulo}</caption>
        <thead className="bg-fondo text-left text-xs">
          <tr>
            <th scope="col" className={TH}>
              Liquidación
            </th>
            <th scope="col" className={TH}>
              Operación / pago
            </th>
            <th scope="col" className={`${TH} text-right`}>
              Bruto
            </th>
            <th scope="col" className={`${TH} text-right`}>
              Descuentos
            </th>
            <th scope="col" className={`${TH} text-right`}>
              Neto
            </th>
            <th scope="col" className={TH}>
              Acreditación en el banco
            </th>
            {datos.puede_operar && (
              <th scope="col" className={TH}>
                <span className="sr-only">Acciones</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody className="divide-y divide-borde">
          {filas.map((x) => {
            return (
              <tr key={x.id} className={x.anulado ? 'text-suave line-through' : ''}>
                <td className={TD}>
                  n.º {x.numero}
                  <span className="block text-xs text-suave">
                    {x.tarjeta} {x.clase_etiqueta.toLowerCase()} · {x.banco}
                  </span>
                  {x.anulado && <span className="block text-xs no-underline">Anulada: {x.motivo_anulacion}</span>}
                </td>
                <td className={`${TD} whitespace-nowrap`}>
                  {fechaCalendario(x.fecha_operacion)}
                  <span className="block text-xs text-suave">pagó el {fechaCalendario(x.fecha_pago)}</span>
                </td>
                <td className={NUM}>{pesos(x.bruto)}</td>
                <td className={NUM}>
                  {pesos(sumar([x.arancel, x.iva, x.otros]))}
                  <span className="block text-xs text-suave">
                    arancel {pesos(x.arancel)} · IVA {pesos(x.iva)}
                    {x.otros !== '0.00' ? ` · otros ${pesos(x.otros)}` : ''}
                  </span>
                </td>
                <td className={NUM}>{pesos(x.neto)}</td>
                <td className={TD}>
                  {x.acreditacion ?? <span className="text-amber-900">Sin acreditación vinculada</span>}
                  {x.aviso && <span className="block text-xs text-amber-900">{x.aviso}</span>}
                </td>
                {datos.puede_operar && (
                  <td className={`${TD} whitespace-nowrap`}>
                    {!x.anulado && (
                      <div className="flex flex-wrap gap-2">
                        <VincularLiquidacion liquidacion={x} acreditables={datos.acreditables} />
                        {!x.acreditacion_id && <AnularLiquidacion liquidacion={x} />}
                      </div>
                    )}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default async function Tarjetas({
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
        Las tarjetas las consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const caja = await accesoCaja();
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  const desde = fechaValida(q.desde) ?? primeroDelMes(hoy);
  const hasta = fechaValida(q.hasta) ?? hoy;
  const r = await leer<TarjetasApi>(
    `/api/v1/bancos/tarjetas?desde=${desde}&hasta=${hasta}`,
    'No pudimos cargar las tarjetas.',
  );
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-borde bg-white p-4">
        <h2 className="font-semibold">Tarjetas: cobros, liquidaciones y cuenta puente</h2>
        <p className="mt-1 text-sm text-suave">
          Lo cobrado con tarjeta entra al banco días después, con la comisión ya descontada. Por eso el cobro del día va
          a una cuenta puente (Debe la cuenta puente, Haber el recurso del ramo) y, cuando la procesadora acredita, la
          liquidación la cancela por el bruto: Debe el banco por el neto y la comisión por la diferencia. La cuenta
          puente queda en cero cuando todo lo cobrado se liquidó.
        </p>
        <form method="get" className="mt-3 flex flex-wrap items-end gap-2">
          <div>
            <label htmlFor="tj-desde" className="block text-sm font-medium">
              Desde
            </label>
            <CampoFecha
              id="tj-desde"
              name="desde"
              defaultValue={desde}
              required
              className="mt-1 rounded-md border border-borde px-2 py-1.5"
            />
          </div>
          <div>
            <label htmlFor="tj-hasta" className="block text-sm font-medium">
              Hasta
            </label>
            <CampoFecha
              id="tj-hasta"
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
              </Link>{' '}
              (grupo «Tarjetas, colectores y ramos»).
            </p>
          )}

          <section aria-labelledby="tj-puente" className="rounded-lg border border-borde bg-white p-4 text-sm">
            <h3 id="tj-puente" className="font-semibold">
              Cuenta puente
            </h3>
            <p className="mt-1 text-suave">
              Cobrado contra liquidado (bruto), por fecha de operación: una liquidación con operaciones viejas cae en el
              día en que se cobraron. Lo pendiente es lo cobrado que la procesadora todavía no liquidó.
            </p>
            <dl className="mt-3 grid gap-3 sm:grid-cols-2">
              {r.datos.pendiente.map((p) => (
                <div key={p.clase} className="rounded-md border border-borde p-3">
                  <dt className="font-medium">{p.clase_etiqueta}: pendiente al {fechaCalendario(hasta)}</dt>
                  <dd className="text-lg font-semibold">{pesos(p.al_cierre)}</dd>
                  <dd className="text-xs text-suave">
                    Venía del período anterior: {pesos(p.anterior)}
                  </dd>
                </div>
              ))}
            </dl>
            {r.datos.puente.length > 0 && (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[32rem]">
                  <caption className="sr-only">Cobrado y liquidado por día</caption>
                  <thead className="bg-fondo text-left text-xs">
                    <tr>
                      <th scope="col" className={TH}>
                        Fecha de operación
                      </th>
                      <th scope="col" className={TH}>
                        Tarjeta
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Cobrado
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Liquidado
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Diferencia
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {r.datos.puente.map((f) => (
                      <tr key={`${f.fecha}-${f.clase}`}>
                        <td className={TD}>{fechaCalendario(f.fecha)}</td>
                        <td className={TD}>{f.clase_etiqueta}</td>
                        <td className={NUM}>{pesos(f.cobrado)}</td>
                        <td className={NUM}>{pesos(f.liquidado)}</td>
                        <td className={`${NUM} ${f.diferencia !== '0.00' ? 'font-semibold text-amber-900' : ''}`}>
                          {pesos(f.diferencia)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section aria-labelledby="tj-cobros" className="rounded-lg border border-borde bg-white p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="tj-cobros" className="font-semibold">
                Cobros con tarjeta del período
              </h3>
              {r.datos.puede_operar && <CargarCobro hoy={hoy} clases={r.datos.clases} ramos={r.datos.ramos} />}
            </div>
            {r.datos.cobros.length === 0 ? (
              <p className="mt-2 text-suave">No hay cobros con tarjeta cargados en el período.</p>
            ) : (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[40rem]">
                  <caption className="sr-only">Cobros con tarjeta</caption>
                  <thead className="bg-fondo text-left text-xs">
                    <tr>
                      <th scope="col" className={TH}>
                        Fecha
                      </th>
                      <th scope="col" className={TH}>
                        Tarjeta
                      </th>
                      <th scope="col" className={TH}>
                        Ramo
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Importe
                      </th>
                      <th scope="col" className={TH}>
                        Libro diario
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {r.datos.cobros.map((c) => {
                      const desc = `${c.tarjeta} ${c.clase_etiqueta.toLowerCase()} del ${fechaCalendario(c.fecha)} por ${pesos(c.importe)}`;
                      return (
                        <tr key={c.id} className={c.anulado ? 'text-suave line-through' : ''}>
                          <td className={TD}>{fechaCalendario(c.fecha)}</td>
                          <td className={TD}>
                            {c.tarjeta} {c.clase_etiqueta.toLowerCase()}
                            {c.detalle && <span className="block text-xs text-suave">{c.detalle}</span>}
                            {c.anulado && <span className="block text-xs">Anulado: {c.motivo_anulacion}</span>}
                          </td>
                          <td className={TD}>{c.ramo_etiqueta}</td>
                          <td className={NUM}>{pesos(c.importe)}</td>
                          <td className={TD}>
                            {c.en_diario ? (
                              `Asiento n.º ${c.en_diario}`
                            ) : c.anulado ? (
                              ''
                            ) : c.de_caja ? (
                              <span className="text-suave">Recibo de caja: se anula en la caja</span>
                            ) : r.datos.puede_operar ? (
                              <AnularCobroTarjeta id={c.id} descripcion={desc} />
                            ) : (
                              <span className="text-suave">Pendiente</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <p className="mt-2 text-xs text-suave">
              El asiento de cada cobro lo pasa Contaduría al libro diario desde{' '}
              <Link href="/contabilidad/desde-tesoreria" className="underline">
                Contabilidad → Asientos de Tesorería
              </Link>
              .
            </p>
          </section>

          <section aria-labelledby="tj-sueltas" className="rounded-lg border border-borde bg-white p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="tj-sueltas" className="font-semibold">
                Liquidaciones sin acreditación ({r.datos.sin_acreditar.length})
              </h3>
              {r.datos.puede_operar && (
                <CargarLiquidacion hoy={hoy} clases={r.datos.clases} cuentas={r.datos.cuentas} />
              )}
            </div>
            <p className="mt-1 text-suave">
              De cualquier fecha. Vinculá cada una con el crédito del extracto en que la procesadora la acreditó
              (registrado como recaudación por canal en la conciliación): de ahí sale el asiento por el bruto.
            </p>
            {r.datos.sin_acreditar.length > 0 && (
              <div className="mt-2">
                <TablaLiquidaciones titulo="Liquidaciones sin acreditación" filas={r.datos.sin_acreditar} datos={r.datos} />
              </div>
            )}
          </section>

          <section aria-labelledby="tj-liq" className="rounded-lg border border-borde bg-white p-4 text-sm">
            <h3 id="tj-liq" className="font-semibold">
              Liquidaciones pagadas del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
            </h3>
            {r.datos.liquidaciones.length === 0 ? (
              <p className="mt-2 text-suave">No hay liquidaciones con fecha de pago en el período.</p>
            ) : (
              <div className="mt-2">
                <TablaLiquidaciones titulo="Liquidaciones pagadas en el período" filas={r.datos.liquidaciones} datos={r.datos} />
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
