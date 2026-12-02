'use client';

import { Pencil, Plus } from 'lucide-react';
import { useActionState, useEffect, useRef, useState } from 'react';

import type { RubroConfigApi } from '@/lib/api';

import { guardarRubro, type EstadoDocumento } from './acciones';

/** Botón y formulario modal para agregar (sin `rubro`) o modificar un rubro. */
export function FormularioRubro({ rubro }: { rubro?: RubroConfigApi }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoDocumento | null, FormData>(async (anterior, datos) => {
    const r = await guardarRubro(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);

  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);

  const sufijo = rubro?.id ?? 'nuevo';
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className={
          rubro
            ? 'inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white'
        }
      >
        {rubro ? <Pencil aria-hidden className="size-4" /> : <Plus aria-hidden className="size-4" />}
        {rubro ? 'Modificar' : 'Agregar rubro'}
      </button>
      {estado?.ok && (
        <p role="status" className="mt-2 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <dialog
        ref={dialogo}
        onClose={() => setAbierto(false)}
        aria-labelledby={`titulo-rubro-${sufijo}`}
        className="m-auto w-[min(30rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        <form action={accion} className="p-5">
          <h2 id={`titulo-rubro-${sufijo}`} className="text-lg font-semibold">
            {rubro ? `Modificar «${rubro.nombre}»` : 'Agregar rubro'}
          </h2>
          {rubro && <input type="hidden" name="id" value={rubro.id} />}
          <label htmlFor={`rubro-${sufijo}`} className="mt-4 block text-sm font-medium">
            Nombre del rubro
          </label>
          <input
            id={`rubro-${sufijo}`}
            name="nombre"
            defaultValue={rubro?.nombre}
            required
            minLength={3}
            maxLength={120}
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />
          {rubro && (
            <label className="mt-4 flex items-center gap-2 text-sm">
              <input type="checkbox" name="activo" defaultChecked={rubro.activo} />
              Se puede elegir en el formulario (desmarcar para dejar de ofrecerlo)
            </label>
          )}
          {estado && !estado.ok && (
            <p role="alert" className="mt-3 text-sm text-error">
              {estado.mensaje}
            </p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={() => setAbierto(false)} className="rounded-md border border-borde px-4 py-2 text-sm">
              Cancelar
            </button>
            <button
              type="submit"
              disabled={guardando}
              className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
