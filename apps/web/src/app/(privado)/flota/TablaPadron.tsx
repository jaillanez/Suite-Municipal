'use client';

import Link from 'next/link';
import { useState } from 'react';

import type { FilaPadronApi } from '@/lib/flota';
import {
  CLASE_SEMAFORO,
  ETIQUETA_DOCUMENTO,
  ETIQUETA_ESTADO_UNIDAD,
  ETIQUETA_SEMAFORO,
  lecturaTexto,
} from '@/lib/flota';

/** Padrón con selección para imprimir los QR de las unidades elegidas. */
export function TablaPadron({ filas }: { filas: FilaPadronApi[] }) {
  const [elegidas, setElegidas] = useState<Set<string>>(new Set());
  const alternar = (id: string) =>
    setElegidas((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const todas = elegidas.size === filas.length;
  return (
    <section aria-labelledby="t-padron" className="rounded-lg border border-borde bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 p-4 pb-0">
        <h2 id="t-padron" className="font-semibold">
          Padrón
        </h2>
        {elegidas.size > 0 ? (
          <Link
            href={`/flota/qr?ids=${[...elegidas].join(',')}`}
            className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white"
          >
            Imprimir QR de {elegidas.size} unidad(es)
          </Link>
        ) : (
          <p className="text-xs text-suave">Marcá unidades para imprimir sus QR.</p>
        )}
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Unidades del padrón de Flota</caption>
          <thead className="bg-fondo text-left">
            <tr>
              <th scope="col" className="px-3 py-2">
                <input
                  type="checkbox"
                  aria-label="Elegir todas"
                  checked={todas}
                  onChange={() => setElegidas(todas ? new Set() : new Set(filas.map((f) => f.unidad.id)))}
                />
              </th>
              <th scope="col" className="px-3 py-2">
                Unidad
              </th>
              <th scope="col" className="px-3 py-2">
                Tipo y modelo
              </th>
              <th scope="col" className="px-3 py-2">
                Sede / área
              </th>
              <th scope="col" className="px-3 py-2">
                Estado
              </th>
              <th scope="col" className="px-3 py-2">
                Documentación
              </th>
              <th scope="col" className="px-3 py-2 text-right">
                Última lectura
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-borde">
            {filas.map((f) => {
              const u = f.unidad;
              return (
                <tr key={u.id}>
                  <td className="px-3 py-2">
                    <input
                      type="checkbox"
                      aria-label={`Elegir ${u.codigo ?? u.dominio_visible}`}
                      checked={elegidas.has(u.id)}
                      onChange={() => alternar(u.id)}
                    />
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <Link href={`/flota/${u.id}`} className="font-medium text-marca-700 underline">
                      {u.dominio_visible || u.nro_chasis || 'Sin patente'}
                    </Link>
                    <span className="block text-xs text-suave">{u.codigo ?? 'Sin confirmar'}</span>
                  </td>
                  <td className="px-3 py-2">
                    {u.tipo_nombre}
                    <span className="block text-xs text-suave">
                      {[u.marca, u.modelo, u.anio].filter(Boolean).join(' ') || '—'}
                    </span>
                  </td>
                  <td className="px-3 py-2">
                    {u.sede || '—'}
                    {u.area_asignada && <span className="block text-xs text-suave">{u.area_asignada}</span>}
                  </td>
                  <td className="px-3 py-2">{ETIQUETA_ESTADO_UNIDAD[u.estado] ?? u.estado}</td>
                  <td className="px-3 py-2">
                    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${CLASE_SEMAFORO[f.semaforo]}`}>
                      {ETIQUETA_SEMAFORO[f.semaforo]}
                    </span>
                    {f.no_debe_salir.length > 0 && (
                      <span className="mt-1 block text-xs font-medium text-error">
                        No debe salir: {f.no_debe_salir.map((d) => ETIQUETA_DOCUMENTO[d] ?? d).join(', ')} vencido
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    {f.ultima_lectura ? lecturaTexto(f.ultima_lectura.valor, f.ultima_lectura.medidor) : '—'}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
