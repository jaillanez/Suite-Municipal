'use client';

import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL } from '@/components/Modal';
import type { EstadoAccion } from '@/lib/contabilidad';
import type { PendientesApi } from '@/lib/diario';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { pasarAlDiario } from '../acciones-diario';

export function PasarAlDiario({
  datos,
  cuenta,
  desde,
  hasta,
  registra,
}: {
  datos: PendientesApi;
  cuenta: string;
  desde: string;
  hasta: string;
  registra: boolean;
}) {
  const listos = datos.propuestos.filter((x) => x.completo && !x.en_diario).map((x) => x.movimiento_id);
  const [tildados, setTildados] = useState<Set<string>>(new Set(listos));
  const [estado, accion, enviando] = useActionState<EstadoAccion | null, FormData>(pasarAlDiario, null);
  const alternar = (id: string) =>
    setTildados((t) => {
      const n = new Set(t);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const elegidos = listos.filter((id) => tildados.has(id));

  if (datos.propuestos.length === 0) {
    return <p className="rounded-lg border border-borde bg-white p-4 text-sm">No hay movimientos en este período.</p>;
  }
  return (
    <form action={accion} className="space-y-3">
      <input type="hidden" name="cuenta_id" value={cuenta} />
      <input type="hidden" name="desde" value={desde} />
      <input type="hidden" name="hasta" value={hasta} />
      <ul className="space-y-2">
        {datos.propuestos.map((x) => {
          const puede = registra && x.completo && !x.en_diario;
          return (
            <li key={x.movimiento_id} className={`rounded-lg border border-borde bg-white p-3 ${x.en_diario ? 'opacity-75' : ''}`}>
              <div className="flex items-start gap-3">
                {registra && (
                  <input
                    type="checkbox"
                    name="movimiento"
                    value={x.movimiento_id}
                    id={`m-${x.movimiento_id}`}
                    disabled={!puede}
                    checked={puede && tildados.has(x.movimiento_id)}
                    onChange={() => alternar(x.movimiento_id)}
                    className="mt-1 size-4"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <label htmlFor={`m-${x.movimiento_id}`} className="font-medium">
                    {fechaCalendario(x.fecha)} · {x.concepto} · {pesos(x.importe)}
                  </label>
                  <p className="text-xs text-suave">
                    {x.tipo}
                    {x.conciliado ? ' · conciliado con el banco' : ' · todavía no está en el banco'}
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
