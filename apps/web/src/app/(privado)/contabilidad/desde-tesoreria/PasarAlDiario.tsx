'use client';

import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL } from '@/components/Modal';
import type { EstadoAccion } from '@/lib/contabilidad';
import type { PropuestoApi } from '@/lib/diario';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

/** Un asiento propuesto para pasar al diario: de un movimiento del banco o de un cobro con tarjeta. */
export interface ItemPasar {
  id: string;
  fecha: string;
  concepto: string;
  importe: string;
  detalle: string; // tipo, conciliado…
  completo: boolean;
  balanceado: boolean;
  faltan: string[];
  lineas: PropuestoApi['lineas'];
  en_diario: PropuestoApi['en_diario'];
}

export function PasarAlDiario({
  items,
  ocultos,
  campo,
  accion: accionServidor,
  vacio,
  registra,
}: {
  items: ItemPasar[];
  ocultos: Record<string, string>;
  /** Nombre del campo de cada casilla (lo lee la acción del servidor). */
  campo: string;
  accion: (anterior: EstadoAccion | null, datos: FormData) => Promise<EstadoAccion>;
  vacio: string;
  registra: boolean;
}) {
  const listos = items.filter((x) => x.completo && !x.en_diario).map((x) => x.id);
  const [tildados, setTildados] = useState<Set<string>>(new Set(listos));
  const [estado, accion, enviando] = useActionState<EstadoAccion | null, FormData>(accionServidor, null);
  const alternar = (id: string) =>
    setTildados((t) => {
      const n = new Set(t);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const elegidos = listos.filter((id) => tildados.has(id));

  if (items.length === 0) {
    return <p className="rounded-lg border border-borde bg-white p-4 text-sm">{vacio}</p>;
  }
  return (
    <form action={accion} className="space-y-3">
      {Object.entries(ocultos).map(([k, v]) => (
        <input key={k} type="hidden" name={k} value={v} />
      ))}
      <ul className="space-y-2">
        {items.map((x) => {
          const puede = registra && x.completo && !x.en_diario;
          return (
            <li key={x.id} className={`rounded-lg border border-borde bg-white p-3 ${x.en_diario ? 'opacity-75' : ''}`}>
              <div className="flex items-start gap-3">
                {registra && (
                  <input
                    type="checkbox"
                    name={campo}
                    value={x.id}
                    id={`m-${x.id}`}
                    disabled={!puede}
                    checked={puede && tildados.has(x.id)}
                    onChange={() => alternar(x.id)}
                    className="mt-1 size-4"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <label htmlFor={`m-${x.id}`} className="font-medium">
                    {fechaCalendario(x.fecha)} · {x.concepto} · {pesos(x.importe)}
                  </label>
                  <p className="text-xs text-suave">
                    {x.detalle}
                    {x.en_diario && ` · en el diario: asiento n.º ${x.en_diario.numero}`}
                    {!x.completo && x.faltan.length > 0 && ` · falta vincular: ${x.faltan.join(', ')}`}
                    {!x.balanceado && ' · no balancea: revisá el movimiento'}
                  </p>
                  <table className="mt-1 w-full text-sm">
                    <tbody>
                      {x.lineas.map((l, i) => (
                        <tr key={i}>
                          <td className={`py-0.5 pr-2 ${l.haber !== '0.00' ? 'pl-6' : ''}`}>
                            {l.cuenta ?? <span className="text-amber-900">Falta vincular: {l.que}</span>}
                          </td>
                          <td className="w-32 py-0.5 pr-2 text-right whitespace-nowrap">
                            {l.debe !== '0.00' ? pesos(l.debe) : ''}
                          </td>
                          <td className="w-32 py-0.5 text-right whitespace-nowrap">{l.haber !== '0.00' ? pesos(l.haber) : ''}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
      {estado && (
        <p role={estado.ok ? 'status' : 'alert'} className={`text-sm ${estado.ok ? 'text-exito' : 'text-error'}`}>
          {estado.mensaje}
        </p>
      )}
      {registra ? (
        <div className="flex flex-wrap items-center justify-end gap-3">
          <span className="text-sm text-suave">
            {elegidos.length} de {listos.length} listos para pasar
          </span>
          <button type="submit" disabled={enviando || elegidos.length === 0} className={CLASE_BOTON_PRINCIPAL}>
            {enviando ? 'Pasando…' : 'Pasar al libro diario'}
          </button>
        </div>
      ) : (
        <p className="text-sm text-suave">Los asientos los pasa al diario un integrante de Contaduría.</p>
      )}
    </form>
  );
}
