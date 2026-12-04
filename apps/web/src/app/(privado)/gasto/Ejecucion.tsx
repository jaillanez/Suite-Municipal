import { nombreOficina, type OficinaApi } from '@/lib/expedientes';
import { fechaCalendario } from '@/lib/fechas';
import { estadoEtapa, PASOS_EJECUCION, type AccesoGastoApi, type EstadoGastoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { AnularFactura, AnularRemito, EmitirCompromiso, RegistrarFactura, RegistrarRemito } from './Recepcion';

const MARCA = {
  hecho: 'border-exito bg-green-50 text-exito',
  actual: 'border-amber-400 bg-amber-50 text-amber-900',
  pendiente: 'border-borde bg-white text-suave',
} as const;

/** Sección «Recepción y compromiso» del pedido, después del decreto: remito conformado y factura de
 *  cada proveedor, y el compromiso de gastos de Contaduría. */
export function Ejecucion({
  estado,
  acceso,
  oficinas,
  oficinaCompras,
  numeroCompromiso,
  hoy,
}: {
  estado: EstadoGastoApi;
  acceso: AccesoGastoApi;
  oficinas: OficinaApi[];
  oficinaCompras: string;
  numeroCompromiso: number;
  hoy: string;
}) {
  const x = estado.ejecucion;
  if (!x.etapa) return null;
  const etapa = x.etapa;
  const of = (c: string) => nombreOficina(oficinas, c);
  const oficinaDe = {
    recepcion: acceso.oficina_suministro,
    facturas: oficinaCompras,
    compromiso: acceso.oficina_contaduria,
  } as const;
  const a = x.acciones;
  const hayAccion = a.remito || a.factura || a.compromiso;
  return (
    <section aria-labelledby="t-ejecucion" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <h2 id="t-ejecucion" className="font-semibold">
          Recepción y compromiso
        </h2>
        <p
          role="status"
          className={`self-start rounded px-2 py-0.5 text-xs font-medium ${etapa === 'comprometido' ? 'bg-green-50 text-exito' : 'bg-amber-50 text-amber-900'}`}
        >
          {x.etapa_etiqueta}
        </p>
      </div>

      <ol className="mt-4 grid gap-2 sm:grid-cols-3">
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

      {hayAccion && (
        <div className="mt-4 flex flex-wrap gap-2">
          {a.remito && <RegistrarRemito estado={estado} hoy={hoy} />}
          {a.factura && <RegistrarFactura estado={estado} hoy={hoy} />}
          {a.compromiso && <EmitirCompromiso estado={estado} numero={numeroCompromiso} />}
        </div>
      )}
      {!hayAccion && etapa !== 'comprometido' && (
        <p className="mt-4 text-sm text-suave">Este paso lo hace {of(oficinaDe[etapa])} cuando recibe el expediente.</p>
      )}

      <div className="mt-4 overflow-x-auto rounded-md border border-borde">
        <table className="w-full text-sm">
          <caption className="sr-only">Remito y factura de cada proveedor</caption>
          <thead className="bg-fondo text-left">
            <tr>
              <th scope="col" className="px-3 py-2">
                Proveedor
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Autorizado
              </th>
              <th scope="col" className="px-3 py-2">
                Remito
              </th>
              <th scope="col" className="px-3 py-2">
                Factura
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-borde">
            {x.proveedores.map((f) => (
              <tr key={f.proveedor_id} className="align-top">
                <td className="px-3 py-2">{f.nombre}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(f.total)}</td>
                <td className="px-3 py-2">
                  {f.remito ? (
                    <>
                      <span className="block">
                        n.º {f.remito.numero} del {fechaCalendario(f.remito.fecha)}
                      </span>
                      {f.remito.observaciones && (
                        <span className="block whitespace-pre-line text-xs text-suave">{f.remito.observaciones}</span>
                      )}
                      {a.anular_remito && !f.factura && (
                        <span className="mt-1 block">
                          <AnularRemito estado={estado} fila={f} />
                        </span>
                      )}
                    </>
                  ) : (
                    <span className="text-suave">Falta</span>
                  )}
                </td>
                <td className="px-3 py-2">
                  {f.factura ? (
                    <>
                      <span className="block">{f.factura.comprobante}</span>
                      <span className="block text-xs text-suave">
                        del {fechaCalendario(f.factura.fecha)} por {pesos(f.factura.importe)}
                        {f.factura.cae && ` · CAE ${f.factura.cae}`}
                      </span>
                      {a.anular_factura && (
                        <span className="mt-1 block">
                          <AnularFactura estado={estado} fila={f} />
                        </span>
                      )}
                    </>
                  ) : (
                    <span className="text-suave">Falta</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {x.compromiso && (
        <div className="mt-4 text-sm">
          <h3 className="font-medium">
            Compromiso de gastos n.º {x.compromiso.numero}/{x.compromiso.anio} del {fechaCalendario(x.compromiso.fecha)}
          </h3>
          <p className="text-suave">
            Imputa definitivamente {pesos(x.compromiso.importe)} · emitido por {x.compromiso.creado_por}
          </p>
        </div>
      )}

      {(x.remitos_anulados.length > 0 || x.facturas_anuladas.length > 0) && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-suave">
            Anulados ({x.remitos_anulados.length + x.facturas_anuladas.length})
          </summary>
          <ul className="mt-2 space-y-1">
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
