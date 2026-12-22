import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoFecha } from '@/components/CampoFecha';
import { type ColectoresApi, fechaValida, porcentaje, primeroDelMes } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { AnularRendicion, CargarRendicion, EditarColector } from '../FormulariosColectores';
import { Imprimir } from '../Imprimir';
import { accesoBancos, accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Colectores' };

const TH = 'px-2 py-1';
const TD = 'px-2 py-1 align-top';
const NUM = 'px-2 py-1 text-right whitespace-nowrap align-top';

export default async function Colectores({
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
        Los colectores los consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const caja = await accesoCaja();
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  const desde = fechaValida(q.desde) ?? primeroDelMes(hoy);
  const hasta = fechaValida(q.hasta) ?? hoy;
  const r = await leer<ColectoresApi>(
    `/api/v1/bancos/colectores?desde=${desde}&hasta=${hasta}`,
    'No pudimos cargar los colectores.',
  );
  const hayActivos = r.ok && r.datos.colectores.some((c) => c.activo);
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-borde bg-white p-4 print:hidden">
        <h2 className="font-semibold">Colectores: rendiciones y comisión</h2>
        <p className="mt-1 text-sm text-suave">
          Cada rendición se registra por todo lo que cobró el colector: Debe donde quedó la plata (efectivo, la cuenta
          del banco o la cuenta puente de la tarjeta) y Haber el recurso del ramo. Su porcentaje no se descuenta en el
          asiento: abajo sale la comisión de cada colector en el período, para el expediente de pago.
        </p>
        <form method="get" className="mt-3 flex flex-wrap items-end gap-2">
          <div>
            <label htmlFor="co-desde" className="block text-sm font-medium">
              Desde
            </label>
            <CampoFecha
              id="co-desde"
              name="desde"
              defaultValue={desde}
              required
              className="mt-1 rounded-md border border-borde px-2 py-1.5"
            />
          </div>
          <div>
            <label htmlFor="co-hasta" className="block text-sm font-medium">
              Hasta
            </label>
            <CampoFecha
              id="co-hasta"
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
            <p
              role="status"
              className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 print:hidden"
            >
              Falta vincular la cuenta contable de: {r.datos.faltan.join(', ')}. Se vinculan en{' '}
              <Link href="/tesoreria/configuracion" className="underline">
                Tesorería → Configuración
              </Link>{' '}
              (grupo «Tarjetas, colectores y ramos»).
            </p>
          )}

          <section aria-labelledby="co-lista" className="rounded-lg border border-borde bg-white p-4 text-sm print:hidden">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="co-lista" className="font-semibold">
                Colectores
              </h3>
              {r.datos.puede_editar && <EditarColector />}
            </div>
            {r.datos.colectores.length === 0 ? (
              <p className="mt-2 text-amber-900">
                Todavía no hay colectores cargados. Agregá cada uno con su número, nombre y porcentaje (por ejemplo,
                n.º 56, 10 %) para poder cargar sus rendiciones.
              </p>
            ) : (
              <ul className="mt-2 divide-y divide-borde">
                {r.datos.colectores.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span className={c.activo ? '' : 'text-suave'}>
                      n.º {c.numero} {c.nombre} · {porcentaje(c.porcentaje)}
                      {!c.activo && ' · dado de baja'}
                    </span>
                    {r.datos.puede_editar && <EditarColector colector={c} />}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="co-comision" className="rounded-lg border border-borde bg-white p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="co-comision" className="font-semibold">
                Comisión de colectores del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
              </h3>
              {r.datos.comisiones.length > 0 && <Imprimir />}
            </div>
            {r.datos.comisiones.length === 0 ? (
              <p className="mt-2 text-suave">No hay rendiciones en el período.</p>
            ) : (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[32rem]">
                  <caption className="sr-only">Comisión por colector</caption>
                  <thead className="bg-fondo text-left text-xs">
                    <tr>
                      <th scope="col" className={TH}>
                        Colector
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Rendiciones
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Cobrado
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Comisión
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {r.datos.comisiones.map((c) => (
                      <tr key={c.numero}>
                        <td className={TD}>{c.colector}</td>
                        <td className={NUM}>{c.rendiciones}</td>
                        <td className={NUM}>{pesos(c.recaudado)}</td>
                        <td className={NUM}>{pesos(c.comision)}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className="border-t-2 border-borde font-semibold">
                    <tr>
                      <th scope="row" colSpan={2} className={`${TD} text-left`}>
                        Total
                      </th>
                      <td className={NUM}>{pesos(r.datos.total_recaudado)}</td>
                      <td className={NUM}>{pesos(r.datos.total_comision)}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
            <p className="mt-2 text-xs text-suave">
              La comisión de cada rendición se calcula con el porcentaje que tenía el colector el día que se cargó. Las
              anuladas no cuentan.
            </p>
          </section>

          <section aria-labelledby="co-rend" className="rounded-lg border border-borde bg-white p-4 text-sm print:hidden">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="co-rend" className="font-semibold">
                Rendiciones del período
              </h3>
              {r.datos.puede_operar && hayActivos && (
                <CargarRendicion
                  hoy={hoy}
                  colectores={r.datos.colectores}
                  ramos={r.datos.ramos}
                  destinos={r.datos.destinos}
                  cuentas={r.datos.cuentas}
                />
              )}
            </div>
            {r.datos.puede_operar && !hayActivos && (
              <p className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-amber-900">
                Para cargar una rendición, primero agregá el colector arriba, en «Colectores»
                {r.datos.puede_editar ? '' : ' (lo agregan Tesorería o un administrador)'}.
              </p>
            )}
            {r.datos.rendiciones.length === 0 ? (
              <p className="mt-2 text-suave">No hay rendiciones cargadas en el período.</p>
            ) : (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[48rem]">
                  <caption className="sr-only">Rendiciones de colectores</caption>
                  <thead className="bg-fondo text-left text-xs">
                    <tr>
                      <th scope="col" className={TH}>
                        Fecha
                      </th>
                      <th scope="col" className={TH}>
                        Colector
                      </th>
                      <th scope="col" className={TH}>
                        Ramo
                      </th>
                      <th scope="col" className={TH}>
                        Entregó
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Cobrado
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        Comisión
                      </th>
                      <th scope="col" className={TH}>
                        Libro diario
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {r.datos.rendiciones.map((x) => {
                      const desc = `Rendición de ${x.colector} del ${fechaCalendario(x.fecha)} por ${pesos(x.importe)}`;
                      return (
                        <tr key={x.id} className={x.anulado ? 'text-suave line-through' : ''}>
                          <td className={TD}>{fechaCalendario(x.fecha)}</td>
                          <td className={TD}>
                            {x.colector}
                            {x.detalle && <span className="block text-xs text-suave">{x.detalle}</span>}
                            {x.anulado && <span className="block text-xs">Anulada: {x.motivo_anulacion}</span>}
                          </td>
                          <td className={TD}>{x.ramo_etiqueta}</td>
                          <td className={TD}>
                            {x.destino_etiqueta}
                            {x.banco && <span className="block text-xs text-suave">{x.banco}</span>}
                          </td>
                          <td className={NUM}>{pesos(x.importe)}</td>
                          <td className={NUM}>
                            {pesos(x.comision)}
                            <span className="block text-xs text-suave">{porcentaje(x.porcentaje)}</span>
                          </td>
                          <td className={TD}>
                            {x.en_diario ? (
                              `Asiento n.º ${x.en_diario}`
                            ) : x.anulado ? (
                              ''
                            ) : (
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-suave">
                                  {x.destino === 'banco' ? 'Sale con el libro banco' : 'Pendiente'}
                                </span>
                                {r.datos.puede_operar && !x.conciliado && <AnularRendicion id={x.id} descripcion={desc} />}
                              </div>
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
              Las rendiciones en efectivo o con tarjeta las pasa Contaduría al libro diario desde{' '}
              <Link href="/contabilidad/desde-tesoreria" className="underline">
                Contabilidad → Asientos de Tesorería
              </Link>
              . Las depositadas en el banco salen con el libro banco de esa cuenta, al conciliar.
            </p>
          </section>

        </>
      )}
    </div>
  );
}
