import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  cantidadLegible,
  claseEstadoPedido,
  columna,
  precioLegible,
  type ArticuloApi,
  type PedidoApi,
  type ProveedorBreveApi,
} from '@/lib/compras';
import { nombreOficina, type DetalleExpedienteApi } from '@/lib/expedientes';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import type { AccesoGastoApi, EstadoGastoApi, FormaApi, NumeracionApi, SaldoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';
import type { AccesoTesoreriaApi, CircuitoApi, NumeracionTesoreriaApi } from '@/lib/tesoreria';

import { Ejecucion } from '../../../gasto/Ejecucion';
import { Tramite } from '../../../gasto/Tramite';
import { Circuito } from '../../../tesoreria/Circuito';
import { accesoCompras, oficinas } from '../../datos';
import {
  Adjudicar,
  AgregarItem,
  AsignarArticulo,
  CargarPresupuesto,
  ConfirmarPedido,
  CorregirPresupuesto,
  EditarItem,
  EditarPedido,
  QuitarItem,
  QuitarPresupuesto,
  Reabrir,
} from './Formularios';

export const metadata: Metadata = { title: 'Pedido de compra' };

function hoySanJuan(): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Argentina/San_Juan',
  }).format(new Date());
}

export default async function Pedido({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const resultado = await accesoCompras();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;

  let pedido: PedidoApi;
  try {
    pedido = await llamarApi<PedidoApi>(`/api/v1/compras/pedidos/${encodeURIComponent(id)}`);
  } catch (e) {
    return (
      <div className="space-y-3">
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {e instanceof ErrorApi ? e.message : 'No pudimos cargar el pedido.'}
        </p>
        <Link href="/compras" className="text-sm text-marca-700 underline">
          Volver a los pedidos
        </Link>
      </div>
    );
  }
  const todas = await oficinas();
  const of = (c: string) => nombreOficina(todas, c);
  const { acciones } = pedido;
  const cotizando = acciones.cotizar;

  // Datos que solo hacen falta para actuar: la próxima foja, los artículos y los proveedores.
  let proximaFoja = 1;
  if (acciones.confirmar || acciones.adjudicar) {
    try {
      const d = await llamarApi<DetalleExpedienteApi>(`/api/v1/expedientes/${pedido.expediente_id}`);
      proximaFoja = d.expediente.ultimo_folio + 1;
    } catch {
      // Si falla, el formulario igual funciona; solo no muestra la foja.
    }
  }
  let articulos: ArticuloApi[] = [];
  let proveedores: ProveedorBreveApi[] = [];
  if (cotizando) {
    [articulos, proveedores] = await Promise.all([
      llamarApi<ArticuloApi[]>('/api/v1/compras/articulos?activos=true').catch(() => []),
      llamarApi<ProveedorBreveApi[]>('/api/v1/compras/proveedores').catch(() => []),
    ]);
  }
  const hoy = hoySanJuan();

  // Autorización del gasto (etapa 8): solo con el cuadro adjudicado.
  let gasto: { estado: EstadoGastoApi; acceso: AccesoGastoApi } | null = null;
  let formas: FormaApi[] = [];
  let saldos: SaldoApi[] = [];
  let numeros = { preventiva: 0, intervencion: 0, compromiso: 0 };
  if (pedido.estado === 'adjudicado') {
    try {
      const [estadoGasto, accesoGasto] = await Promise.all([
        llamarApi<EstadoGastoApi>(`/api/v1/gasto/pedidos/${encodeURIComponent(pedido.id)}`),
        llamarApi<AccesoGastoApi>('/api/v1/gasto/acceso'),
      ]);
      gasto = { estado: estadoGasto, acceso: accesoGasto };
      const a = estadoGasto.acciones;
      if (a.preventiva || a.intervencion || estadoGasto.ejecucion.acciones.compromiso) {
        [formas, saldos, numeros] = await Promise.all([
          a.preventiva ? llamarApi<FormaApi[]>('/api/v1/gasto/formas?activas=true') : Promise.resolve([]),
          a.preventiva ? llamarApi<SaldoApi[]>('/api/v1/gasto/saldos') : Promise.resolve([]),
          llamarApi<NumeracionApi>('/api/v1/gasto/numeracion'),
        ]);
      }
    } catch {
      gasto = null; // si falla, el cuadro se sigue viendo; la sección avisa abajo
    }
  }
  // Orden de pago y pago (etapa 10): solo con el compromiso de gastos.
  let pago: { circuito: CircuitoApi; acceso: AccesoTesoreriaApi; numeroOrden: number } | null = null;
  let errorPago = false;
  if (gasto?.estado.ejecucion.compromiso) {
    try {
      const [circuito, accesoTesoreria] = await Promise.all([
        llamarApi<CircuitoApi>(`/api/v1/tesoreria/pedidos/${encodeURIComponent(pedido.id)}`),
        llamarApi<AccesoTesoreriaApi>('/api/v1/tesoreria/acceso'),
      ]);
      const numeroOrden = circuito.acciones.orden
        ? (await llamarApi<NumeracionTesoreriaApi>('/api/v1/tesoreria/numeracion')).orden_pago
        : 0;
      pago = { circuito, acceso: accesoTesoreria, numeroOrden };
    } catch {
      errorPago = true;
    }
  }
  const conPresupuestos = pedido.presupuestos.length > 0;
  const adjudicado = pedido.estado === 'adjudicado';

  return (
    <div className="space-y-6">
      <section aria-labelledby="t-pedido" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 id="t-pedido" className="text-xl font-semibold">
              Pedido n.º {pedido.numero}/{pedido.anio}
            </h2>
            <p className="mt-1">
              <Link href={`/expedientes/${pedido.expediente_id}`} className="text-marca-700 underline">
                Expediente {pedido.expediente}
              </Link>
              : {pedido.asunto}
            </p>
          </div>
          <span className={`self-start ${claseEstadoPedido(pedido.estado)}`}>{pedido.estado_etiqueta}</span>
        </div>
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-suave">Solicita</dt>
            <dd>{of(pedido.oficina_solicitante)}</dd>
          </div>
          <div>
            <dt className="text-suave">Destino</dt>
            <dd>{of(pedido.oficina_destino)}</dd>
          </div>
          <div>
            <dt className="text-suave">Fecha</dt>
            <dd>{fechaCalendario(pedido.fecha)}</dd>
          </div>
          <div>
            <dt className="text-suave">El expediente está en</dt>
            <dd className="font-medium">{of(pedido.expediente_en)}</dd>
          </div>
        </dl>
        {pedido.observaciones && <p className="mt-3 text-sm whitespace-pre-line">{pedido.observaciones}</p>}
        <p className="mt-3 text-xs text-suave">
          Armado por {pedido.creado_por}.
          {pedido.confirmado_en && ` Confirmado por ${pedido.confirmado_por} el ${fechaHora(pedido.confirmado_en)}.`}
          {pedido.adjudicado_en && ` Adjudicado por ${pedido.adjudicado_por} el ${fechaHora(pedido.adjudicado_en)}.`}
        </p>
        {pedido.estado === 'confirmado' && !cotizando && (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            La cotización la hace Compras cuando el expediente llega a {of(acceso.oficina_compras)}.
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {acciones.editar && (
            <>
              <AgregarItem pedido={pedido} />
              <EditarPedido pedido={pedido} oficinas={todas} />
            </>
          )}
          {acciones.confirmar && <ConfirmarPedido pedido={pedido} proximaFoja={proximaFoja} />}
          {cotizando && (
            <CargarPresupuesto pedido={pedido} proveedores={proveedores} hoy={hoy} maximo={acceso.max_presupuestos} />
          )}
          {acciones.adjudicar && <Adjudicar pedido={pedido} proximaFoja={proximaFoja} />}
          {acciones.reabrir && <Reabrir pedido={pedido} />}
        </div>
      </section>

      <section aria-labelledby="t-cuadro">
        <h2 id="t-cuadro" className="mb-2 font-semibold">
          {conPresupuestos ? 'Cuadro comparativo' : 'Artículos pedidos'}{' '}
          <span className="font-normal text-suave">({pedido.items.length})</span>
        </h2>
        {pedido.items.length === 0 ? (
          <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
            Todavía no hay artículos. {acciones.editar ? 'Tocá «Agregar artículo».' : ''}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            <table className="w-full text-sm">
              <caption className="sr-only">
                Artículos del pedido con el precio unitario de cada presupuesto y el menor precio
              </caption>
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Artículo
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Cantidad
                  </th>
                  {pedido.presupuestos.map((p) => (
                    <th key={p.id} scope="col" className="px-3 py-2 text-right">
                      {columna(p.columna)}
                      <span className="block text-xs font-normal text-suave">{p.proveedor_nombre}</span>
                    </th>
                  ))}
                  {conPresupuestos && (
                    <th scope="col" className="px-3 py-2 text-right">
                      Menor precio
                    </th>
                  )}
                  {(acciones.editar || cotizando) && (
                    <th scope="col" className="px-3 py-2">
                      <span className="sr-only">Acciones</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {pedido.items.map((i) => (
                  <tr key={i.id}>
                    <td className="px-3 py-2">
                      <span className="block">
                        {i.orden}. {i.descripcion}
                      </span>
                      {i.articulo && (
                        <span className="block text-xs text-suave">
                          Cód. {i.articulo.codigo} · {i.articulo.descripcion}
                        </span>
                      )}
                      {i.motivo_adjudicacion && (
                        <span className="block text-xs text-amber-900">
                          No es el menor precio: {i.motivo_adjudicacion}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      {cantidadLegible(i.cantidad)} {i.unidad}
                    </td>
                    {pedido.presupuestos.map((p) => {
                      const precio = p.precios[i.id];
                      const esMenor = i.con_menor_precio.includes(p.id);
                      const ganador = i.adjudicado_a === p.id;
                      return (
                        <td
                          key={p.id}
                          className={`px-3 py-2 text-right whitespace-nowrap ${esMenor ? 'bg-green-50 font-medium' : ''} ${ganador ? 'outline outline-2 -outline-offset-2 outline-exito' : ''}`}
                        >
                          {precio ? precioLegible(precio) : <span className="text-suave">—</span>}
                          {ganador && <span className="block text-xs text-exito">Adjudicado</span>}
                        </td>
                      );
                    })}
                    {conPresupuestos && (
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        {i.importe_menor ? pesos(i.importe_menor) : <span className="text-error">Sin cotizar</span>}
                      </td>
                    )}
                    {(acciones.editar || cotizando) && (
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap justify-end gap-1">
                          {acciones.editar && (
                            <>
                              <EditarItem pedido={pedido} item={i} />
                              <QuitarItem pedido={pedido} item={i} />
                            </>
                          )}
                          {cotizando && <AsignarArticulo pedido={pedido} item={i} articulos={articulos} />}
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
              {conPresupuestos && (
                <tfoot className="bg-fondo font-medium">
                  <tr>
                    <th scope="row" colSpan={2} className="px-3 py-2 text-left">
                      Total cotizado
                    </th>
                    {pedido.presupuestos.map((p) => (
                      <td key={p.id} className="px-3 py-2 text-right whitespace-nowrap">
                        {pesos(p.total_cotizado)}
                      </td>
                    ))}
                    <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(pedido.total_menor_precio)}</td>
                    {(acciones.editar || cotizando) && <td />}
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        )}
      </section>

      {conPresupuestos && (
        <section aria-labelledby="t-presupuestos">
          <h2 id="t-presupuestos" className="mb-2 font-semibold">
            {adjudicado ? 'Adjudicación por proveedor' : 'Presupuestos cargados'}
          </h2>
          <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
            {pedido.presupuestos.map((p) => (
              <li key={p.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="font-medium">
                    {columna(p.columna)}: {p.proveedor_nombre}
                  </p>
                  <p className="text-xs text-suave">
                    Presupuesto del {fechaCalendario(p.fecha)} · cargado por {p.cargado_por}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {adjudicado && <span className="font-medium">{pesos(p.total_adjudicado)}</span>}
                  {cotizando && (
                    <>
                      <CorregirPresupuesto pedido={pedido} presupuesto={p} hoy={hoy} />
                      <QuitarPresupuesto pedido={pedido} presupuesto={p} />
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
          {adjudicado && (
            <p className="mt-2 text-right font-semibold">Total adjudicado: {pesos(pedido.total_adjudicado)}</p>
          )}
        </section>
      )}

      {pedido.estado === 'adjudicado' &&
        (gasto ? (
          <Tramite
            estado={gasto.estado}
            acceso={gasto.acceso}
            oficinas={todas}
            formas={formas}
            saldos={saldos}
            numeros={numeros}
            hoy={hoy}
          />
        ) : (
          <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
            No pudimos cargar la autorización del gasto. Probá de nuevo en unos minutos.
          </p>
        ))}

      {gasto && (
        <Ejecucion
          estado={gasto.estado}
          acceso={gasto.acceso}
          oficinas={todas}
          oficinaCompras={acceso.oficina_compras}
          numeroCompromiso={numeros.compromiso}
          hoy={hoy}
        />
      )}

      {pago && (
        <Circuito
          pedido={pedido.id}
          circuito={pago.circuito}
          acceso={pago.acceso}
          oficinas={todas}
          numeroOrden={pago.numeroOrden}
        />
      )}
      {errorPago && (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          No pudimos cargar la orden de pago. Probá de nuevo en unos minutos.
        </p>
      )}

      <Link href="/compras" className="inline-block text-sm text-marca-700 underline">
        Volver a los pedidos
      </Link>
    </div>
  );
}
