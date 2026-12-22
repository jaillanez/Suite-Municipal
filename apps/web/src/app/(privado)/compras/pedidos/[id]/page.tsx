import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  cambioLegible,
  cantidadLegible,
  claseEstadoPedido,
  columna,
  precioLegible,
  type ContratacionApi,
  type CotizacionApi,
  type NecesidadBreveApi,
  type PedidoApi,
  type ProveedorBreveApi,
  type RubroApi,
  type SeguimientoApi,
  type UltimosPreciosApi,
} from '@/lib/compras';
import { nombreOficina, type DetalleExpedienteApi } from '@/lib/expedientes';
import { fechaCalendario, fechaHora, hoySanJuan } from '@/lib/fechas';
import type { AccesoGastoApi, EstadoGastoApi, FormaApi, NumeracionApi, SaldoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';
import type { AccesoTesoreriaApi, CircuitoApi, NumeracionTesoreriaApi } from '@/lib/tesoreria';

import { Ejecucion } from '../../../gasto/Ejecucion';
import { Tramite } from '../../../gasto/Tramite';
import { Circuito } from '../../../tesoreria/Circuito';
import { accesoCompras, oficinas } from '../../datos';
import { Contratacion } from './Contratacion';
import { PedidoDePrecios } from './Cotizacion';
import { Seguimiento } from './Seguimiento';
import {
  Adjudicar,
  AgregarItem,
  CargarPresupuesto,
  ConfirmarPedido,
  CorregirPresupuesto,
  EditarItem,
  EditarPedido,
  QuitarItem,
  QuitarPresupuesto,
  Reabrir,
  UltimoPagado,
} from './Formularios';

export const metadata: Metadata = { title: 'Pedido de compra' };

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
          Volver a Compras
        </Link>
      </div>
    );
  }
  const todas = await oficinas();
  const of = (c: string) => nombreOficina(todas, c);
  const { acciones } = pedido;
  const cotizando = acciones.cotizar;

  // Datos que solo hacen falta para actuar: la próxima foja, los proveedores y las opciones del pedido.
  let proximaFoja = 1;
  if (acciones.confirmar || acciones.adjudicar) {
    try {
      const d = await llamarApi<DetalleExpedienteApi>(`/api/v1/expedientes/${pedido.expediente_id}`);
      proximaFoja = d.expediente.ultimo_folio + 1;
    } catch {
      // Si falla, el formulario igual funciona; solo no muestra la foja.
    }
  }
  let proveedores: ProveedorBreveApi[] = [];
  if (cotizando) proveedores = await llamarApi<ProveedorBreveApi[]>('/api/v1/compras/proveedores').catch(() => []);
  let rubros: RubroApi[] = [];
  let partidas: SaldoApi[] = [];
  let necesidades: NecesidadBreveApi[] = [];
  if (acciones.editar) {
    [rubros, partidas, necesidades] = await Promise.all([
      llamarApi<RubroApi[]>('/api/v1/compras/rubros').catch(() => []),
      llamarApi<SaldoApi[]>(`/api/v1/gasto/saldos?anio=${pedido.anio}`).catch(() => []),
      llamarApi<NecesidadBreveApi[]>(`/api/v1/compras/necesidades?anio=${pedido.anio}`).catch(() => []),
    ]);
  }
  const seguimiento = await llamarApi<SeguimientoApi>(
    `/api/v1/compras/pedidos/${encodeURIComponent(pedido.id)}/seguimiento`,
  ).catch(() => null);
  const hoy = hoySanJuan();
  const cotizacion =
    pedido.estado === 'borrador'
      ? null
      : await llamarApi<CotizacionApi>(`/api/v1/compras/pedidos/${encodeURIComponent(pedido.id)}/cotizacion`).catch(
          () => null,
        );

  const contratacion = await llamarApi<ContratacionApi>(
    `/api/v1/compras/pedidos/${encodeURIComponent(pedido.id)}/contratacion`,
  ).catch(() => null);

  // Qué se pagó antes por lo mismo: sirve mientras se cotiza y para revisar lo adjudicado.
  const antecedentes =
    pedido.estado === 'borrador'
      ? null
      : await llamarApi<UltimosPreciosApi>(
          `/api/v1/compras/pedidos/${encodeURIComponent(pedido.id)}/ultimos-precios`,
        ).catch(() => null);
  const ultimos = antecedentes?.precios ?? [];

  // Autorización del gasto (etapa 8): solo con el cuadro adjudicado.
  let gasto: { estado: EstadoGastoApi; acceso: AccesoGastoApi } | null = null;
  let formas: FormaApi[] = [];
  let saldos: SaldoApi[] = [];
  let numeros = { preventiva: 0, intervencion: 0, compromiso: 0, orden_compra: 0 };
  if (pedido.estado === 'adjudicado') {
    try {
      const [estadoGasto, accesoGasto] = await Promise.all([
        llamarApi<EstadoGastoApi>(`/api/v1/gasto/pedidos/${encodeURIComponent(pedido.id)}`),
        llamarApi<AccesoGastoApi>('/api/v1/gasto/acceso'),
      ]);
      gasto = { estado: estadoGasto, acceso: accesoGasto };
      const a = estadoGasto.acciones;
      const e = estadoGasto.ejecucion.acciones;
      if (a.preventiva || a.intervencion || e.compromiso || e.orden_compra) {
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
  // La preventiva lleva el tipo que eligió Compras, aunque después se haya dado de baja.
  const elegida = contratacion?.elegida;
  if (elegida) formas = [{ id: elegida.id, nombre: elegida.nombre, activa: true }];
  // Orden de pago y pago: uno por cada compromiso de gastos (una compra en partes tiene varios).
  let pago: { circuitos: CircuitoApi[]; acceso: AccesoTesoreriaApi; numeroOrden: number } | null = null;
  let errorPago = false;
  const compromisos = gasto?.estado.ejecucion.compromisos ?? [];
  if (compromisos.length > 0) {
    try {
      const [circuitos, accesoTesoreria] = await Promise.all([
        Promise.all(
          compromisos.map((c) =>
            llamarApi<CircuitoApi>(`/api/v1/tesoreria/pedidos/${encodeURIComponent(pedido.id)}?compromiso=${c.id}`),
          ),
        ),
        llamarApi<AccesoTesoreriaApi>('/api/v1/tesoreria/acceso'),
      ]);
      const numeroOrden = circuitos.some((c) => c.acciones.orden)
        ? (await llamarApi<NumeracionTesoreriaApi>('/api/v1/tesoreria/numeracion')).orden_pago
        : 0;
      pago = { circuitos, acceso: accesoTesoreria, numeroOrden };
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
          <div>
            <dt className="text-suave">Rubro</dt>
            <dd>{pedido.rubro ?? 'Sin indicar'}</dd>
          </div>
          <div>
            <dt className="text-suave">Valor estimado</dt>
            <dd>{pedido.valor_estimado ? pesos(pedido.valor_estimado) : 'Sin indicar'}</dd>
          </div>
          <div>
            <dt className="text-suave">Se necesita para el</dt>
            <dd>{pedido.fecha_necesaria ? fechaCalendario(pedido.fecha_necesaria) : 'Sin indicar'}</dd>
          </div>
          <div>
            <dt className="text-suave">Lugar de entrega</dt>
            <dd>{pedido.lugar_entrega || 'Sin indicar'}</dd>
          </div>
          <div className="sm:col-span-2 lg:col-span-4">
            <dt className="text-suave">Para qué se necesita</dt>
            <dd className="whitespace-pre-line">{pedido.justificacion || 'Sin indicar'}</dd>
          </div>
          {pedido.observaciones && (
            <div className="sm:col-span-2 lg:col-span-4">
              <dt className="text-suave">Observaciones</dt>
              <dd className="whitespace-pre-line">{pedido.observaciones}</dd>
            </div>
          )}
        </dl>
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
        {acciones.editar && (pedido.faltan.length > 0 || pedido.items.length === 0) && (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            Para confirmar el pedido falta:{' '}
            {[...pedido.faltan, ...(pedido.items.length === 0 ? ['al menos un artículo'] : [])].join(', ')}.
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {acciones.editar && (
            <>
              <AgregarItem pedido={pedido} />
              <EditarPedido
                pedido={pedido}
                oficinas={todas}
                rubros={rubros}
                saldos={partidas}
                necesidades={necesidades}
                seguimiento={seguimiento}
              />
            </>
          )}
          {acciones.confirmar && <ConfirmarPedido pedido={pedido} proximaFoja={proximaFoja} />}
          {cotizando && (
            <CargarPresupuesto
              pedido={pedido}
              proveedores={proveedores}
              ultimos={ultimos}
              hoy={hoy}
              maximo={acceso.max_presupuestos}
            />
          )}
          {acciones.adjudicar && <Adjudicar pedido={pedido} contratacion={contratacion} proximaFoja={proximaFoja} />}
          {acciones.reabrir && <Reabrir pedido={pedido} />}
        </div>
      </section>

      {seguimiento ? (
        <Seguimiento datos={seguimiento} oficinas={todas} />
      ) : (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          No pudimos cargar el recorrido de la compra. Probá de nuevo en unos minutos.
        </p>
      )}

      {contratacion ? (
        <Contratacion pedido={pedido} datos={contratacion} hoy={hoy} />
      ) : (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          No pudimos cargar el tipo de contratación. Probá de nuevo en unos minutos.
        </p>
      )}

      {cotizacion && <PedidoDePrecios pedido={pedido} cotizacion={cotizacion} />}
      {!cotizacion && pedido.estado !== 'borrador' && (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          No pudimos cargar el pedido de precios. Probá de nuevo en unos minutos.
        </p>
      )}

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
                  {acciones.editar && (
                    <th scope="col" className="px-3 py-2">
                      <span className="sr-only">Acciones</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {pedido.items.map((i) => {
                  const ultimo = ultimos.find((u) => u.item_id === i.id);
                  return (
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
                      <UltimoPagado ultimo={ultimo} />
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
                      const cambio = ultimo?.cambios.find((c) => c.presupuesto_id === p.id);
                      return (
                        <td
                          key={p.id}
                          className={`px-3 py-2 text-right whitespace-nowrap ${esMenor ? 'bg-green-50 font-medium' : ''} ${ganador ? 'outline outline-2 -outline-offset-2 outline-exito' : ''}`}
                        >
                          {precio ? precioLegible(precio) : <span className="text-suave">—</span>}
                          {cambio && (
                            <span
                              className={`block text-xs font-normal ${cambio.alto ? 'text-amber-900' : 'text-suave'}`}
                            >
                              {cambio.alto && '⚠ '}
                              {cambioLegible(cambio.variacion_pct)}
                            </span>
                          )}
                          {ganador && <span className="block text-xs text-exito">Adjudicado</span>}
                        </td>
                      );
                    })}
                    {conPresupuestos && (
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        {i.importe_menor ? (
                          pesos(i.importe_menor)
                        ) : (
                          <span className={i.desierto ? 'text-suave' : 'text-error'}>
                            {i.desierto ? 'Desierto' : 'Sin cotizar'}
                          </span>
                        )}
                      </td>
                    )}
                    {acciones.editar && (
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap justify-end gap-1">
                          <EditarItem pedido={pedido} item={i} />
                          <QuitarItem pedido={pedido} item={i} />
                        </div>
                      </td>
                    )}
                  </tr>
                  );
                })}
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
                    {acciones.editar && <td />}
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        )}
        {conPresupuestos && ultimos.length > 0 && (
          <p className="mt-2 text-xs text-suave">
            Debajo de cada precio, cuánto cambió respecto del último pagado por el mismo artículo y unidad.
            {antecedentes?.aviso_suba_pct != null && ` ⚠ marca las subas de más de ${antecedentes.aviso_suba_pct} %.`}
          </p>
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
                    {columna(p.columna)}:{' '}
                    <Link href={`/compras/informes/proveedores/${p.proveedor_id}`} className="text-marca-700 underline">
                      {p.proveedor_nombre}
                    </Link>
                  </p>
                  <p className="text-xs text-suave">
                    Presupuesto del {fechaCalendario(p.fecha)} · cargado por {p.cargado_por}
                    {p.valido_hasta && ` · válido hasta el ${fechaCalendario(p.valido_hasta)}`}
                    {p.plazo_entrega && ` · entrega: ${p.plazo_entrega}`}
                    {p.forma_pago && ` · pago: ${p.forma_pago}`}
                  </p>
                  {p.archivo && (
                    <a
                      href={`/compras/pedidos/${pedido.id}/presupuestos/${p.id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-sm text-marca-700 underline"
                    >
                      Ver el original<span className="sr-only"> de {p.proveedor_nombre}</span>
                    </a>
                  )}
                  {p.avisos.map((a) => (
                    <p key={a} className="mt-1 text-sm text-amber-900">
                      ⚠ {a}
                    </p>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {adjudicado && <span className="font-medium">{pesos(p.total_adjudicado)}</span>}
                  {cotizando && (
                    <>
                      {!p.del_proveedor && <CorregirPresupuesto pedido={pedido} presupuesto={p} ultimos={ultimos} hoy={hoy} />}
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
          numeroOrdenCompra={numeros.orden_compra}
          hoy={hoy}
        />
      )}

      {pago?.circuitos.map((circuito) => (
        <Circuito
          key={circuito.compromiso_id}
          pedido={pedido.id}
          circuito={circuito}
          acceso={pago.acceso}
          oficinas={todas}
          numeroOrden={pago.numeroOrden}
        />
      ))}
      {errorPago && (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          No pudimos cargar la orden de pago. Probá de nuevo en unos minutos.
        </p>
      )}

      <Link href="/compras" className="inline-block text-sm text-marca-700 underline">
        Volver a Compras
      </Link>
    </div>
  );
}
