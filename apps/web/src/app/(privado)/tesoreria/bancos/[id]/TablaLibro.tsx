'use client';

import { ChevronDown, ChevronRight } from 'lucide-react';
import { useState } from 'react';

import type { MovimientoApi } from '@/lib/bancos';
import { agruparPorDia, claseSentido } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { AnularMovimiento } from '../../FormulariosFondos';

const ORIGEN: Record<string, string> = {
  pago: 'Tesorería (pago)',
  caja: 'Caja',
  extracto: 'Desde el extracto',
  transferencia: 'Transferencia propia',
  manual: 'Tesorería',
};

/**
 * Movimientos del libro banco agrupados por día. Cada día se abre o se cierra con la flecha;
 * cerrado muestra lo que entró, lo que salió y el saldo al cierre. Al imprimir sale todo abierto.
 */
export function TablaLibro({
  mostrados,
  todos,
  opera,
  abiertos,
}: {
  mostrados: MovimientoApi[];
  todos: MovimientoApi[];
  opera: boolean;
  /** Si los días empiezan abiertos (por ejemplo, al buscar). */
  abiertos: boolean;
}) {
  const dias = agruparPorDia(mostrados, todos);
  const [abierto, setAbierto] = useState<Set<string>>(() => new Set(abiertos ? dias.map((d) => d.fecha) : []));

  function alternar(fecha: string) {
    setAbierto((a) => {
      const n = new Set(a);
      if (n.has(fecha)) n.delete(fecha);
      else n.add(fecha);
      return n;
    });
  }

  return (
    <>
      <div className="flex flex-wrap gap-2 px-4 pb-3 print:hidden">
        <button
          type="button"
          onClick={() => setAbierto(new Set(dias.map((d) => d.fecha)))}
          className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm"
        >
          Abrir todos los días
        </button>
        <button
          type="button"
          onClick={() => setAbierto(new Set())}
          className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm"
        >
          Cerrar todos los días
        </button>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full">
          <caption className="sr-only">Movimientos del libro banco, agrupados por día</caption>
          <thead className="bg-fondo text-left">
            <tr>
              <th scope="col" className="px-3 py-2">
                Fecha
              </th>
              <th scope="col" className="px-3 py-2">
                Concepto
              </th>
              <th scope="col" className="px-3 py-2">
                Comprobante
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Importe
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Saldo
              </th>
              <th scope="col" className="px-3 py-2">
                Conciliación
              </th>
              <th scope="col" className="px-3 py-2 print:hidden">
                <span className="sr-only">Acciones</span>
              </th>
            </tr>
          </thead>
          {dias.map((dia) => {
            const visible = abierto.has(dia.fecha);
            const Flecha = visible ? ChevronDown : ChevronRight;
            return (
              <tbody key={dia.fecha} className="divide-y divide-borde border-t-2 border-borde">
                <tr className="bg-marca-50">
                  <th scope="rowgroup" colSpan={3} className="px-3 py-2 text-left font-semibold">
                    <button
                      type="button"
                      onClick={() => alternar(dia.fecha)}
                      aria-expanded={visible}
                      className="inline-flex items-center gap-1.5"
                    >
                      <Flecha aria-hidden className="size-4 print:hidden" />
                      {fechaCalendario(dia.fecha)}
                      <span className="text-xs font-normal text-suave">
                        ({dia.movimientos.length} {dia.movimientos.length === 1 ? 'movimiento' : 'movimientos'})
                      </span>
                    </button>
                  </th>
                  <td className="px-3 py-2 text-right text-xs whitespace-nowrap">
                    <span className="block text-exito">Entró {pesos(dia.entro)}</span>
                    <span className="block text-error">Salió {pesos(dia.salio.replace('-', ''))}</span>
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    <span className="block text-xs text-suave">Saldo al cierre</span>
                    <span className="font-semibold">{dia.saldo_cierre === null ? '—' : pesos(dia.saldo_cierre)}</span>
                  </td>
                  <td colSpan={2} />
                </tr>
                {dia.movimientos.map((m) => (
                  <tr
                    key={m.id}
                    className={`${visible ? '' : 'hidden print:table-row'} ${m.anulado ? 'text-suave' : ''}`}
                  >
                    <td className="px-3 py-2 whitespace-nowrap">{fechaCalendario(m.fecha)}</td>
                    <td className="px-3 py-2">
                      <span className={`block ${m.anulado ? 'line-through' : ''}`}>{m.concepto}</span>
                      <span className="block text-xs text-suave">
                        {m.tipo_etiqueta} · {ORIGEN[m.origen] ?? m.origen}
                        {m.anulado && ` · Anulado: ${m.motivo_anulacion}`}
                      </span>
                    </td>
                    <td className="px-3 py-2">{m.comprobante || '—'}</td>
                    <td
                      className={`px-3 py-2 text-right whitespace-nowrap ${m.anulado ? 'line-through' : claseSentido(m.importe_con_signo)}`}
                    >
                      {pesos(m.importe_con_signo)}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      {m.saldo === null ? '—' : pesos(m.saldo)}
                    </td>
                    <td className="px-3 py-2 text-xs whitespace-nowrap">
                      {m.anulado ? '' : m.conciliado ? 'Conciliado' : 'Sin conciliar'}
                    </td>
                    <td className="px-3 py-2 text-right print:hidden">
                      {opera && m.anulable && <AnularMovimiento movimiento={m} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            );
          })}
        </table>
      </div>
    </>
  );
}
