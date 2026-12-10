'use client';

import { Pencil } from 'lucide-react';
import { useActionState, useEffect, useRef, useState } from 'react';

import type { ModeloTextoApi } from '@/lib/asistente';

import { guardarModeloTexto, type EstadoDocumento } from './acciones';

/** Modificar el texto sugerido en gris de un modelo (nota inicial, providencia de pase…). */
export function FormularioModelo({ modelo }: { modelo: ModeloTextoApi }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoDocumento | null, FormData>(async (anterior, datos) => {
    const r = await guardarModeloTexto(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);

  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);

  const id = `modelo-${modelo.clave}`;
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        aria-label={`Modificar el modelo «${modelo.titulo}»`}
        className="inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo"
      >
        <Pencil aria-hidden className="size-4" />
        Modificar
      </button>
      {estado?.ok && (
        <p role="status" className="mt-2 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <dialog
        ref={dialogo}
        onClose={() => setAbierto(false)}
        aria-labelledby={`titulo-${id}`}
        className="m-auto w-[min(36rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        <form action={accion} className="p-5">
          <h2 id={`titulo-${id}`} className="text-lg font-semibold">
            {modelo.titulo}
          </h2>
          <input type="hidden" name="clave" value={modelo.clave} />
          <label htmlFor={id} className="mt-4 block text-sm font-medium">
            Texto sugerido
          </label>
          <textarea
            id={id}
            name="texto"
            defaultValue={modelo.texto}
            maxLength={4000}
            rows={8}
            aria-describedby={`${id}-ayuda`}
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />
          <p id={`${id}-ayuda`} className="mt-1 text-xs text-suave">
            Se completa solo con los datos del expediente: {'{asunto}'}, {'{expediente}'} (por ejemplo 1-EDU-2026),{' '}
            {'{oficina}'} (la que escribe), {'{oficina_destino}'} (a la que se pasa) y {'{motivo}'} (por ejemplo «para la
            imputación preventiva», o nada). Vacío = no se sugiere texto.
          </p>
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
