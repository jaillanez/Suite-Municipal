import Link from 'next/link';

import { nombreOficina, type OficinaApi } from '@/lib/expedientes';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import { estadoEtapaPago, PASOS_PAGO, porcentaje, type AccesoTesoreriaApi, type CircuitoApi } from '@/lib/tesoreria';

import { AnularOrden, AnularPago, EmitirOrden, Intervenir, Pagar, Recibo } from './Formularios';

const MARCA = {
  hecho: 'border-exito bg-green-50 text-exito',
  actual: 'border-amber-400 bg-amber-50 text-amber-900',
  pendiente: 'border-borde bg-white text-suave',
} as const;

/** Sección «Orden de pago y pago» del pedido, después del compromiso de gastos. */
export function Circuito({
  pedido,
  circuito,
  acceso,
  oficinas,
  numeroOrden,
}: {
  pedido: string;
  circuito: CircuitoApi;
  acceso: AccesoTesoreriaApi;
  oficinas: OficinaApi[];
  numeroOrden: number;
}) {
  const c = circuito;
  if (!c.etapa) return null;
  const etapa = c.etapa;
  const compromiso = c.compromiso_id ?? '';
  // Con varias entregas hay un compromiso (y una orden de pago) por cada tanda de facturas.
  const n = c.compromisos.findIndex((x) => x.id === c.compromiso_id);
  const actual = c.compromisos.length > 1 ? c.compromisos[n] : undefined;
  const titulo = `t-pago-${compromiso}`;
  const of = (x: string) => nombreOficina(oficinas, x);
  const oficinaDe = {
    orden: acceso.oficina_contaduria,
    intervencion: acceso.oficina_auditoria,
    pago: acceso.oficina_tesoreria,
    recibos: acceso.oficina_tesoreria,
  } as const;
  const a = c.acciones;
  const o = c.orden;
  const numero = o ? `${o.numero}/${o.anio}` : '';
  const hayAccion = a.orden || a.intervencion || a.anular_orden;
  return (
    <section aria-labelledby={titulo} className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <h2 id={titulo} className="font-semibold">
          Orden de pago y pago
          {actual && ` ${n + 1} de ${c.compromisos.length}: compromiso n.º ${actual.numero}/${actual.anio}, ${pesos(actual.importe)}`}
        </h2>
        <p
          role="status"
          className={`self-start rounded px-2 py-0.5 text-xs font-medium ${etapa === 'pagada' ? 'bg-green-50 text-exito' : 'bg-amber-50 text-amber-900'}`}
        >
          {c.etapa_etiqueta}
        </p>
      </div>

      <ol className="mt-4 grid gap-2 sm:grid-cols-3">
        {PASOS_PAGO.map((p, i) => {
          const e = estadoEtapaPago(p.etapa, etapa);
          return (
            <li key={p.etapa} className={`rounded-md border px-3 py-2 text-sm ${MARCA[e]}`}>
              <span className="block font-medium">
                {i + 10}. {p.titulo}
              </span>
              <span className="block text-xs">{of(oficinaDe[p.etapa])}</span>
              <span className="sr-only">
                {e === 'hecho' ? 'Hecho' : e === 'actual' ? 'Falta este paso' : 'Pendiente'}
              </span>
            </li>
          );
        })}
      </ol>

      {hayAccion && (
        <div className="mt-4 flex flex-wrap gap-2">
          {a.orden && <EmitirOrden pedido={pedido} compromiso={compromiso} circuito={c} numero={numeroOrden} />}
          {a.intervencion && o && <Intervenir pedido={pedido} compromiso={compromiso} numero={numero} />}
          {a.anular_orden && o && <AnularOrden pedido={pedido} compromiso={compromiso} numero={numero} />}
        </div>
      )}
      {!hayAccion && !a.pagar && !a.recibo && etapa !== 'pagada' && (
        <p className="mt-4 text-sm text-suave">Este paso lo hace {of(oficinaDe[etapa])} cuando recibe el expediente.</p>
      )}

      {o && (
        <div className="mt-4 flex flex-col gap-1 text-sm sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="font-medium">
              Orden de pago n.º {numero} del {fechaCalendario(o.fecha)} por {pesos(o.importe)}
            </h3>
            <p className="text-suave">
              Emitida por {o.creada_por}
              {o.vencimiento && ` · vence la obligación el ${fechaCalendario(o.vencimiento)}`}
            </p>
          </div>
          <Link href={`/tesoreria/ordenes/${o.id}`} className="text-marca-700 underline">
            Ver para imprimir y firmar
          </Link>
        </div>
      )}

      {c.intervenciones.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {c.intervenciones.map((i) => (
            <li key={`${i.anio}-${i.numero}`}>
              <span className="font-medium">
                Intervención concomitante n.º {i.numero} del {fechaCalendario(i.fecha)}:
              </span>{' '}
              <span className={i.resultado === 'observada' ? 'text-error' : 'text-exito'}>{i.resultado_etiqueta}</span>
              {i.observaciones && <span className="block whitespace-pre-line text-xs text-suave">{i.observaciones}</span>}
            </li>
          ))}
        </ul>
      )}

      {c.filas.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-md border border-borde">
          <table className="w-full text-sm">
            <caption className="sr-only">Beneficiarios de la orden de pago</caption>
            <thead className="bg-fondo text-left">
              <tr>
                <th scope="col" className="px-3 py-2">
                  Beneficiario
                </th>
                <th scope="col" className="px-3 py-2 text-right">
                  Importe
                </th>
                <th scope="col" className="px-3 py-2">
                  Pago
                </th>
                <th scope="col" className="px-3 py-2">
                  Recibo
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borde">
              {c.filas.map((f) => (
                <tr key={f.linea_id} className="align-top">
                  <td className="px-3 py-2">
                    <span className="block">{f.proveedor_nombre}</span>
                    <span className="block text-xs text-suave">
                      CUIT {f.cuit} · {f.factura} · {f.medio_etiqueta}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(f.importe)}</td>
                  <td className="px-3 py-2">
                    {f.pago ? (
                      <>
                        <span className="block">
                          {f.pago.medio_etiqueta} n.º {f.pago.comprobante} del {fechaCalendario(f.pago.fecha)}
                        </span>
                        <span className="block text-xs text-suave">{f.pago.cuenta}</span>
                        <span className="block text-xs">
                          Retenciones {pesos(f.pago.retenciones)} · neto {pesos(f.pago.neto)}
                        </span>
                        {f.pago.detalle_retenciones
                          .filter((r) => r.certificado)
                          .map((r) => (
                            <span key={r.id} className="block text-xs">
                              {acceso.ve_retenciones ? (
                                <Link href={`/tesoreria/certificados/${r.id}`} className="text-marca-700 underline">
                                  Certificado {r.certificado}
                                </Link>
                              ) : (
                                <>Certificado {r.certificado}</>
                              )}{' '}
                              · {r.tipo_nombre}
                              {r.alicuota ? ` ${porcentaje(r.alicuota)}` : ''}: {pesos(r.importe)}
                              {r.motivo_ajuste && ` (calculado ${pesos(r.calculado)}; ${r.motivo_ajuste})`}
                            </span>
                          ))}
                        {a.anular_pago && !f.pago.recibo_numero && (
                          <span className="mt-1 block">
                            <AnularPago pedido={pedido} compromiso={compromiso} pago={f.pago} />
                          </span>
                        )}
                      </>
                    ) : a.pagar ? (
                      <Pagar pedido={pedido} compromiso={compromiso} fila={f} circuito={c} />
                    ) : (
                      <span className="text-suave">Falta</span>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    {f.pago?.recibo_numero ? (
                      <span>
                        n.º {f.pago.recibo_numero} del {fechaCalendario(f.pago.recibo_fecha)}
                      </span>
                    ) : f.pago && a.recibo ? (
                      <Recibo pedido={pedido} compromiso={compromiso} pago={f.pago} hoy={c.hoy} />
                    ) : (
                      <span className="text-suave">Falta</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(c.anuladas.length > 0 || c.pagos_anulados.length > 0) && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-suave">Anulados ({c.anuladas.length + c.pagos_anulados.length})</summary>
          <ul className="mt-2 space-y-1">
            {c.anuladas.map((x) => (
              <li key={x.id}>
                Orden de pago n.º {x.numero}/{x.anio}: anulada por {x.anulada_por}. {x.motivo_anulacion}
              </li>
            ))}
            {c.pagos_anulados.map((p) => (
              <li key={p.id}>
                Pago a {p.proveedor_nombre} ({p.medio_etiqueta.toLowerCase()} n.º {p.comprobante}): anulado por{' '}
                {p.anulado_por}. {p.motivo_anulacion}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
