'use client';

import Link from 'next/link';
import { startTransition, useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL } from '@/components/Modal';
import type { BorradorApi } from '@/lib/flota';
import { ETIQUETA_ORIGEN } from '@/lib/flota';
import type { EstadoAccion } from '@/lib/presupuesto';

import { useAviso } from '../../presupuesto/Avisos';
import { confirmarBorradores } from '../acciones';

/** Lo que conviene revisar antes de confirmar. */
function faltantes(b: BorradorApi): string[] {
  const u = b.unidad;
  const f: string[] = [];
  if (!u.dominio && !u.nro_chasis && !u.nro_motor) f.push('patente (o chasis o motor)');
  if (u.tipo === 'OTRO') f.push('tipo');
  if (!u.sede) f.push('sede');
  if (!u.marca) f.push('marca');
  return f;
}

export function ListaBorradores({ borradores, opera }: { borradores: BorradorApi[]; opera: boolean }) {
  const [elegidos, setElegidos] = useState<Set<string>>(new Set());
  const avisar = useAviso();
  const [estado, confirmar, enviando] = useActionState<EstadoAccion | null, FormData>(async (a, d) => {
    const r = await confirmarBorradores(a, d);
    if (r.ok) {
      setElegidos(new Set());
      avisar(r.mensaje);
    }
    return r;
  }, null);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const d = new FormData();
        for (const id of elegidos) d.append('ids', id);
        startTransition(() => confirmar(d));
      }}
    >
      <ul className="mt-3 divide-y divide-borde">
        {borradores.map((b) => {
          const u = b.unidad;
          const falta = faltantes(b);
          return (
            <li key={u.id} className="flex flex-wrap items-start gap-3 py-3">
              {opera && (
                <input
                  type="checkbox"
                  className="mt-1"
                  aria-label={`Elegir ${u.dominio_visible || u.nro_chasis || 'borrador'}`}
                  checked={elegidos.has(u.id)}
                  onChange={() =>
                    setElegidos((s) => {
                      const n = new Set(s);
                      if (n.has(u.id)) n.delete(u.id);
                      else n.add(u.id);
                      return n;
                    })
                  }
                />
              )}
              <div className="min-w-0 flex-1">
                <Link href={`/flota/${u.id}`} className="font-medium text-marca-700 underline">
                  {u.dominio_visible || u.nro_chasis || u.nro_motor || 'Sin patente'}
                </Link>{' '}
                <span className="text-sm text-suave">
                  {u.tipo_nombre} · {[u.marca, u.modelo, u.anio].filter(Boolean).join(' ') || 'sin marca ni modelo'} ·{' '}
                  {u.sede || 'sin sede'} · {b.fotos} foto(s)
                </span>
                {falta.length > 0 && <p className="mt-1 text-xs text-amber-900">Falta: {falta.join(', ')}.</p>}
                <p className="mt-1 text-xs text-suave">
                  Datos de:{' '}
                  {[...new Set(Object.values(b.procedencias).map((p) => ETIQUETA_ORIGEN[p.origen] ?? p.origen))].join(', ') ||
                    '—'}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
      {estado && !estado.ok && (
        <p role="alert" className="mt-3 text-sm text-error">
          {estado.mensaje}
        </p>
      )}
      {opera && (
        <div className="mt-4 flex flex-wrap items-center justify-end gap-3">
          <button
            type="button"
            className="text-sm underline"
            onClick={() => setElegidos(new Set(borradores.map((b) => b.unidad.id)))}
          >
            Elegir todos
          </button>
          <button type="submit" disabled={enviando || elegidos.size === 0} className={CLASE_BOTON_PRINCIPAL}>
            {enviando ? 'Confirmando…' : `Confirmar ${elegidos.size || ''} elegido(s)`}
          </button>
        </div>
      )}
    </form>
  );
}
