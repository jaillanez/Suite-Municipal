import { cantidadLegible, precioLegible } from '@/lib/compras';
import { nombreOficina, type OficinaApi } from '@/lib/expedientes';
import { fechaCalendario } from '@/lib/fechas';
import {
  estadoEtapa,
  PASOS_EJECUCION,
  type AccesoGastoApi,
  type EntregaApi,
  type EstadoGastoApi,
  type FilaProveedorApi,
  type OrdenCompraApi,
} from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import {
  AnularFactura,
  AnularOrdenCompra,
  AnularRemito,
  CerrarOrdenCompra,
  EmitirCompromiso,
  HacerOrdenCompra,
  RegistrarEntrega,
  RegistrarFactura,
} from './Recepcion';

const MARCA = {
  hecho: 'border-exito bg-green-50 text-exito',
  actual: 'border-amber-400 bg-amber-50 text-amber-900',
  pendiente: 'border-borde bg-white text-suave',
} as const;

/** Qué trajo una entrega: «Azúcar: 20 Kilogramo (se rechazaron 5: Bolsas rotas)». */
function detalleEntrega(orden: OrdenCompraApi, e: EntregaApi): string[] {
  return orden.renglones.flatMap((r) => {
    const l = e.lineas.find((x) => x.linea_id === r.id);
    if (!l) return [];
    const mal =
      Number(l.rechazada) > 0 ? ` (se rechazaron ${cantidadLegible(l.rechazada)}: ${l.motivo_rechazo})` : '';
    return [`${r.descripcion}: ${cantidadLegible(l.cantidad)} ${r.unidad}${mal}`];
  });
}

function Orden({
  estado,
  fila,
  orden,
  hoy,
}: {
  estado: EstadoGastoApi;
  fila: FilaProveedorApi;
  orden: OrdenCompraApi;
  hoy: string;
}) {
  const a = estado.ejecucion.acciones;
  const abierta = orden.estado === 'pendiente' || orden.estado === 'parcial';
  const sinFacturar = orden.entregas.some((e) => e.factura_id === null);
  const condiciones = [
    orden.plazo_entrega && `Entrega: ${orden.plazo_entrega}`,
    orden.entregar_antes && `Entregar antes del ${fechaCalendario(orden.entregar_antes)}`,
    orden.lugar_entrega && `Lugar: ${orden.lugar_entrega}`,
    orden.forma_pago && `Pago: ${orden.forma_pago}`,
  ].filter(Boolean);
  const facturaDe = (e: EntregaApi) => orden.facturas.find((f) => f.id === e.factura_id);
  return (
    <>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
        <p>
          <span className="font-medium">
            Orden de compra n.º {orden.numero}/{orden.anio}
          </span>{' '}
          del {fechaCalendario(orden.fecha)} · {orden.modalidad_etiqueta}
        </p>
        <a
          href={`/compras/pedidos/${estado.pedido_id}/orden-compra/${orden.id}`}
          target="_blank"
          rel="noreferrer"
          className="text-marca-700 underline"
        >
          Ver la orden en PDF<span className="sr-only"> de {fila.nombre}</span>
        </a>
      </div>
      {condiciones.length > 0 && <p className="mt-1 text-xs text-suave">{condiciones.join(' · ')}</p>}
      {orden.observaciones && <p className="mt-1 whitespace-pre-line text-xs text-suave">{orden.observaciones}</p>}
      {orden.estado === 'cerrada' && (
        <p className="mt-1 text-xs text-suave">
          Cerrada con lo entregado por {orden.cerrada_por}: {orden.motivo_cierre}
        </p>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        {a.remito && abierta && <RegistrarEntrega estado={estado} orden={orden} proveedor={fila.nombre} hoy={hoy} />}
        {a.factura && sinFacturar && (
          <RegistrarFactura estado={estado} orden={orden} proveedor={fila.nombre} hoy={hoy} />
        )}
        {a.cerrar_orden_compra && orden.estado !== 'completa' && (orden.entregas.length > 0 || orden.estado === 'cerrada') && (
          <CerrarOrdenCompra estado={estado} orden={orden} />
        )}
        {a.anular_orden_compra && orden.entregas.length === 0 && <AnularOrdenCompra estado={estado} orden={orden} />}
      </div>

      <div className="mt-3 overflow-x-auto rounded-md border border-borde">
        <table className="w-full text-sm">
          <caption className="sr-only">Renglones de la orden de {fila.nombre}</caption>
          <thead className="bg-fondo text-left">
            <tr>
              <th scope="col" className="px-3 py-2">
                Renglón
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Pedido
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Recibido
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Falta
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Facturado
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Importe
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-borde">
            {orden.renglones.map((r) => (
              <tr key={r.id} className="align-top">
                <td className="min-w-40 px-3 py-2">
                  <span className="block">{r.descripcion}</span>
                  <span className="block text-xs text-suave">
                    {r.unidad} a {precioLegible(r.precio_unitario)}
                  </span>
                </td>
                <td className="px-3 py-2 text-right">{cantidadLegible(r.cantidad)}</td>
                <td className="px-3 py-2 text-right">{cantidadLegible(r.recibida)}</td>
                <td className={`px-3 py-2 text-right ${Number(r.pendiente) > 0 ? 'font-medium text-amber-900' : ''}`}>
                  {cantidadLegible(r.pendiente)}
                </td>
                <td className="px-3 py-2 text-right">{cantidadLegible(r.facturada)}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(r.importe)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {orden.vencimientos.length > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer">
            Meses conformados: {orden.vencimientos.filter((v) => v.remito_id).length} de {orden.vencimientos.length}
          </summary>
          <ul className="mt-2 grid gap-1 sm:grid-cols-3">
            {orden.vencimientos.map((v) => (
              <li key={v.id} className={v.remito_id ? 'text-exito' : 'text-suave'}>
                Mes {v.numero}: {fechaCalendario(v.fecha)} · {v.remito_id ? 'conformado' : 'pendiente'}
              </li>
            ))}
          </ul>
        </details>
      )}

      {orden.entregas.length > 0 && (
        <div className="mt-3 text-sm">
          <h4 className="font-medium">Entregas</h4>
          <ul className="mt-1 divide-y divide-borde">
            {orden.entregas.map((e) => (
              <li key={e.id} className="flex flex-wrap items-start justify-between gap-2 py-2">
                <div>
                  <p>
                    Remito n.º {e.numero} del {fechaCalendario(e.fecha)}{' '}
                    <span className="text-suave">
                      · {facturaDe(e) ? `en la ${facturaDe(e)?.comprobante}` : 'sin facturar'}
                    </span>
                  </p>
                  {detalleEntrega(orden, e).map((d) => (
                    <p key={d} className="text-xs text-suave">
                      {d}
                    </p>
                  ))}
                  {e.observaciones && <p className="whitespace-pre-line text-xs text-suave">{e.observaciones}</p>}
                </div>
                {a.anular_remito && e.factura_id === null && <AnularRemito estado={estado} entrega={e} />}
              </li>
            ))}
          </ul>
        </div>
      )}

      {orden.facturas.length > 0 && (
        <div className="mt-3 text-sm">
          <h4 className="font-medium">Facturas</h4>
          <ul className="mt-1 divide-y divide-borde">
            {orden.facturas.map((f) => (
              <li key={f.id} className="flex flex-wrap items-start justify-between gap-2 py-2">
                <div>
                  <p>
                    {f.comprobante} del {fechaCalendario(f.fecha)} por {pesos(f.importe)}
                  </p>
                  <p className="text-xs text-suave">
                    {f.compromiso ? `Compromiso n.º ${f.compromiso}` : 'Sin compromiso todavía'}
                    {f.cae && ` · CAE ${f.cae}`}
                  </p>
                </div>
                {a.anular_factura && !f.compromiso && <AnularFactura estado={estado} factura={f} />}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

/** Sección «Orden de compra, entregas y compromiso» del pedido, después del decreto. */
export function Ejecucion({
  estado,
  acceso,
  oficinas,
  oficinaCompras,
  numeroCompromiso,
  numeroOrdenCompra,
  hoy,
}: {
  estado: EstadoGastoApi;
  acceso: AccesoGastoApi;
  oficinas: OficinaApi[];
  oficinaCompras: string;
  numeroCompromiso: number;
  numeroOrdenCompra: number;
  hoy: string;
}) {
  const x = estado.ejecucion;
  if (!x.etapa) return null;
  const etapa = x.etapa;
  const terminada = etapa === 'comprometido' || etapa === 'sin_entregas';
  const of = (c: string) => nombreOficina(oficinas, c);
  const oficinaDe = {
    orden_compra: oficinaCompras,
    recepcion: acceso.oficina_suministro,
    facturas: oficinaCompras,
    compromiso: acceso.oficina_contaduria,
  } as const;
  const a = x.acciones;
  const hayAccion = a.orden_compra || a.remito || a.factura || a.compromiso;
  const anulados = x.ordenes_anuladas.length + x.remitos_anulados.length + x.facturas_anuladas.length;
  return (
    <section aria-labelledby="t-ejecucion" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <h2 id="t-ejecucion" className="font-semibold">
          Orden de compra, entregas y compromiso
        </h2>
        <p
          role="status"
          className={`self-start rounded px-2 py-0.5 text-xs font-medium ${terminada ? 'bg-green-50 text-exito' : 'bg-amber-50 text-amber-900'}`}
        >
          {x.etapa_etiqueta}
        </p>
      </div>

      <ol className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {PASOS_EJECUCION.map((p, n) => {
          const e = estadoEtapa(p.etapa, etapa);
          return (
            <li key={p.etapa} className={`rounded-md border px-3 py-2 text-sm ${MARCA[e]}`}>
              <span className="block font-medium">
                {n + 6}. {p.titulo}
              </span>
              <span className="block text-xs">{of(oficinaDe[p.etapa])}</span>
              <span className="sr-only">
                {e === 'hecho' ? 'Hecho' : e === 'actual' ? 'Falta este paso' : 'Pendiente'}
              </span>
            </li>
          );
        })}
      </ol>

      {a.compromiso && (
        <div className="mt-4">
          <EmitirCompromiso estado={estado} numero={numeroCompromiso} />
        </div>
      )}
      {!hayAccion && etapa !== 'comprometido' && etapa !== 'sin_entregas' && (
        <p className="mt-4 text-sm text-suave">Este paso lo hace {of(oficinaDe[etapa])} cuando recibe el expediente.</p>
      )}

      <div className="mt-4 space-y-4">
        {x.proveedores.map((f) => (
          <section key={f.proveedor_id} aria-label={f.nombre} className="rounded-md border border-borde p-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h3 className="font-medium">{f.nombre}</h3>
              <p className="text-sm">
                {pesos(f.total)}
                {f.orden && <span className="text-suave"> · {f.orden.estado_etiqueta}</span>}
              </p>
            </div>
            {f.orden ? (
              <Orden estado={estado} fila={f} orden={f.orden} hoy={hoy} />
            ) : (
              <div className="mt-2">
                {a.orden_compra ? (
                  <HacerOrdenCompra estado={estado} fila={f} numero={numeroOrdenCompra} hoy={hoy} />
                ) : (
                  <p className="text-sm text-suave">Falta la orden de compra.</p>
                )}
              </div>
            )}
          </section>
        ))}
      </div>

      {x.compromisos.length > 0 && (
        <ul className="mt-4 space-y-1 text-sm">
          {x.compromisos.map((c) => (
            <li key={c.id}>
              <span className="font-medium">
                Compromiso de gastos n.º {c.numero}/{c.anio} del {fechaCalendario(c.fecha)}
              </span>{' '}
              por {pesos(c.importe)} <span className="text-suave">· emitido por {c.creado_por}</span>
            </li>
          ))}
        </ul>
      )}

      {anulados > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-suave">Anulados ({anulados})</summary>
          <ul className="mt-2 space-y-1">
            {x.ordenes_anuladas.map((o) => (
              <li key={o.id}>
                Orden de compra n.º {o.numero}/{o.anio} de {o.proveedor_nombre}: anulada por {o.anulada_por}.{' '}
                {o.motivo_anulacion}
              </li>
            ))}
            {x.remitos_anulados.map((r) => (
              <li key={r.id}>
                Remito n.º {r.numero} de {r.proveedor_nombre}: anulado por {r.anulado_por}. {r.motivo_anulacion}
              </li>
            ))}
            {x.facturas_anuladas.map((f) => (
              <li key={f.id}>
                {f.comprobante} de {f.proveedor_nombre}: anulada por {f.anulada_por}. {f.motivo_anulacion}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
