'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO } from '@/components/Modal';

import { useAviso } from '../../presupuesto/Avisos';
import { abrirFicha, type Guardado } from '../acciones';
import { EnlaceRegistro, useBase } from './EnlaceRegistro';

/** Página de carga: los grupos de campos y, siempre a la vista, Guardar y lo que haya que corregir. */
export function Formulario({
  titulo,
  accion,
  ocultos,
  volver,
  children,
}: {
  titulo: string;
  accion: (datos: FormData) => Promise<Guardado>;
  ocultos: Record<string, string>;
  /** La ficha a la que se vuelve, sin la sección; vacío, la búsqueda. */
  volver: string;
  children: React.ReactNode;
}) {
  const router = useRouter();
  const base = useBase();
  const avisar = useAviso();
  const [error, setError] = useState<{ mensaje: string; repetido?: string } | null>(null);
  const [guardando, guardar] = useTransition();

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    guardar(async () => {
      const r = await accion(datos);
      if (!r.ok) {
        setError(r);
        return;
      }
      avisar(r.mensaje);
      router.push(`${base}/${r.ir}`);
    });
  }

  function abrirLaQueEsta(documento: string) {
    guardar(async () => {
      const r = await abrirFicha(documento);
      if (r.ok) router.push(`${base}/personas/${r.id}`);
      else setError({ mensaje: r.mensaje });
    });
  }

  return (
    // Lo que se corrige deja de estar mal: el aviso se va con el primer cambio.
    <form onSubmit={enviar} onChange={() => setError(null)} aria-label={titulo} className="space-y-4">
      <h2 className="text-lg font-semibold">{titulo}</h2>
      {Object.entries(ocultos).map(([nombre, valor]) => (
        <input key={nombre} type="hidden" name={nombre} value={valor} />
      ))}
      {children}
      <div className="sticky bottom-0 -mx-4 flex flex-wrap items-center justify-end gap-2 border-t border-borde bg-white px-4 py-3">
        {error && (
          <p role="alert" className="mr-auto text-sm text-error max-sm:w-full">
            {error.mensaje}{' '}
            {error.repetido && (
              <button
                type="button"
                onClick={() => abrirLaQueEsta(error.repetido ?? '')}
                disabled={guardando}
                className="font-medium underline"
              >
                Ver su ficha
              </button>
            )}
          </p>
        )}
        <EnlaceRegistro a={volver} className={`${CLASE_BOTON_SECUNDARIO} text-center max-sm:flex-1 max-sm:py-3`}>
          Cancelar
        </EnlaceRegistro>
        <button type="submit" disabled={guardando} className={`${CLASE_BOTON_PRINCIPAL} max-sm:flex-1 max-sm:py-3`}>
          {guardando ? 'Guardando…' : 'Guardar'}
        </button>
      </div>
    </form>
  );
}
