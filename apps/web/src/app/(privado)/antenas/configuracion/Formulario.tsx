'use client';

import { startTransition, useActionState } from 'react';

import { CLASE_BOTON_PRINCIPAL } from '@/lib/clases';
import type { EstadoAccion } from '@/lib/presupuesto';

import { useAviso } from '../../presupuesto/Avisos';

/** Un formulario en la pantalla. Se envía a mano para que, si hay un error, no se borre lo escrito. */
export function Formulario({
  accion,
  children,
}: {
  accion: (anterior: EstadoAccion | null, datos: FormData) => Promise<EstadoAccion>;
  children: React.ReactNode;
}) {
  const avisar = useAviso();
  const [estado, ejecutar, enviando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await accion(anterior, datos);
    if (r.ok) avisar(r.mensaje);
    return r;
  }, null);
  return (
    <form
      className="rounded-md border border-borde bg-white p-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        const datos = new FormData(e.currentTarget);
        startTransition(() => ejecutar(datos));
      }}
    >
      {children}
      {estado && !estado.ok && (
        <p role="alert" className="mt-3 text-error">
          {estado.mensaje}
        </p>
      )}
      <div className="mt-4 flex justify-end">
        <button type="submit" disabled={enviando} className={CLASE_BOTON_PRINCIPAL}>
          {enviando ? 'Guardando…' : 'Guardar'}
        </button>
      </div>
    </form>
  );
}
