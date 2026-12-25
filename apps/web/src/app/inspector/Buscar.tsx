'use client';

import { useDeferredValue, useMemo, useState } from 'react';

import { CLASE_CAMPO } from '@/lib/clases';
import { type ComercioLocal, buscarComercios } from '@/lib/inspector/buscar';

export function Buscar({ comercios, ir }: { comercios: ComercioLocal[]; ir: (vista: string) => void }) {
  const [q, setQ] = useState('');
  const buscado = useDeferredValue(q);
  const filas = useMemo(() => buscarComercios(comercios, buscado), [comercios, buscado]);
  const alcanza = buscado.trim().length >= 3 || /^\d+$/.test(buscado.trim());
  return (
    <>
      <label htmlFor="b-q" className="block text-sm font-medium">
        Nombre, titular, domicilio, inscripción o CUIT
        <input
          id="b-q"
          type="search"
          value={q}
          maxLength={100}
          autoComplete="off"
          onChange={(e) => setQ(e.target.value)}
          className={`${CLASE_CAMPO} min-h-12 text-base`}
        />
      </label>
      <div aria-live="polite">
        {alcanza && filas.length === 0 && <p className="text-suave">No hay ninguno que coincida.</p>}
        <ul className="divide-y divide-borde rounded-lg border border-borde bg-white empty:hidden">
          {filas.map((c) => (
            <li key={c.id}>
              <button type="button" onClick={() => ir(`visita/comercio/${c.id}`)} className="w-full p-3 text-left">
                <span className="block font-medium">{c.nombre}</span>
                <span className="block text-sm text-suave">
                  {[c.domicilio, c.titular, c.inscripto && c.inscripcion ? `Inscripción ${c.inscripcion}` : 'Sin inscripción']
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <button
        type="button"
        onClick={() => ir('visita/nuevo')}
        className="min-h-12 w-full rounded-md border border-borde bg-white px-3 font-medium"
      >
        No está: registrar la visita igual
      </button>
    </>
  );
}
