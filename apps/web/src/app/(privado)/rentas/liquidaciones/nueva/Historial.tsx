import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import type { HistorialApi } from '@/lib/rentas';

/** Lo que ya pagó y lo que tiene para pagar, con la aclaración de qué no está. */
export function Historial({ historial: h }: { historial: HistorialApi }) {
  return (
    <section aria-label="Lo que ya pagó" className="mt-5 border-t border-borde pt-4 text-sm">
      {h.pendientes.length > 0 && (
        <div className="mb-4 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">
          <p className="font-medium">Ya tiene liquidaciones sin pagar</p>
          <ul>
            {h.pendientes.map((p) => (
              <li key={p.id} className="mt-1 flex justify-between gap-3">
                <span>
                  <a href={`/rentas/liquidaciones/${p.id}`} target="_blank" rel="noreferrer" className="underline">
                    {p.numero}
                  </a>
                  , vence el {fechaCalendario(p.vence_el)}
                </span>
                <span className="shrink-0 tabular-nums">{pesos(p.importe)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <h4 className="font-semibold">Lo que ya pagó</h4>
      {h.pagos.length === 0 ? (
        <p className="mt-1">No hay pagos registrados en la caja de 1908 con ese DNI o CUIT.</p>
      ) : (
        <ul tabIndex={0} aria-label="Pagos" className="mt-1 max-h-80 overflow-y-auto">
          {h.pagos.map((p) => (
            <li key={p.recibo} className="border-t border-borde py-2 first:border-t-0">
              <p className="flex justify-between gap-3 font-medium">
                <span>
                  {fechaCalendario(p.fecha)} · Recibo {p.recibo}
                </span>
                <span className="shrink-0 tabular-nums">{pesos(p.importe)}</span>
              </p>
              {p.lineas.map((l, i) => (
                <p key={i} className="mt-0.5 flex justify-between gap-3">
                  <span className="min-w-0 break-words">
                    {l.concepto}
                    {l.detalle && <span className="block text-xs text-suave">{l.detalle}</span>}
                  </span>
                  {p.lineas.length > 1 && <span className="shrink-0 tabular-nums text-suave">{pesos(l.importe)}</span>}
                </p>
              ))}
            </li>
          ))}
        </ul>
      )}
      {h.hay_mas_pagos && <p className="mt-1 text-suave">Se muestran los {h.pagos.length} pagos más recientes.</p>}
      <p className="mt-3 rounded-md bg-fondo px-3 py-2 text-xs text-suave">
        {h.solo_propios
          ? 'Muestra solo los aranceles que liquida tu oficina, cobrados en la caja de 1908.'
          : 'Muestra solo lo cobrado en la caja de 1908.'}{' '}
        Los pagos anteriores y los hechos en Rapipago, el banco o la web están en el sistema actual de Rentas. Acá no se ve
        si tiene deuda.
      </p>
    </section>
  );
}
