'use client';

import { Pencil, Plus } from 'lucide-react';
import { useActionState, useEffect, useRef, useState } from 'react';

import type { DocumentoRequeridoApi } from '@/lib/api';

import { guardarDocumentoRequerido, type EstadoDocumento } from './acciones';

/** Botón y formulario modal para agregar (sin `documento`) o modificar un documento exigido. */
export function FormularioDocumento({ documento }: { documento?: DocumentoRequeridoApi }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoDocumento | null, FormData>(
    async (anterior, datos) => {
      const resultado = await guardarDocumentoRequerido(anterior, datos);
      if (resultado.ok) setAbierto(false);
      return resultado;
    },
    null,
  );

  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);

  const sufijo = documento?.id ?? 'nuevo';
  const titulo = documento ? `Modificar «${documento.nombre}»` : 'Agregar documento exigido';
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className={
          documento
            ? 'inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white'
        }
      >
        {documento ? <Pencil aria-hidden className="size-4" /> : <Plus aria-hidden className="size-4" />}
        {documento ? 'Modificar' : 'Agregar documento'}
      </button>
      {estado?.ok && (
        <p role="status" className="mt-2 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <dialog
        ref={dialogo}
        onClose={() => setAbierto(false)}
        aria-labelledby={`titulo-doc-${sufijo}`}
        className="m-auto w-[min(34rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        <form action={accion} className="p-5">
          <h2 id={`titulo-doc-${sufijo}`} className="text-lg font-semibold">
            {titulo}
          </h2>
          {documento && <input type="hidden" name="id" value={documento.id} />}

          <label htmlFor={`nombre-${sufijo}`} className="mt-4 block text-sm font-medium">
            Nombre del documento
          </label>
          <input
            id={`nombre-${sufijo}`}
            name="nombre"
            defaultValue={documento?.nombre}
            required
            minLength={3}
            maxLength={120}
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />

          <label htmlFor={`descripcion-${sufijo}`} className="mt-4 block text-sm font-medium">
            Descripción para el proveedor <span className="font-normal text-suave">(opcional)</span>
          </label>
          <textarea
            id={`descripcion-${sufijo}`}
            name="descripcion"
            defaultValue={documento?.descripcion}
            maxLength={500}
            rows={3}
            aria-describedby={`ayuda-descripcion-${sufijo}`}
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />
          <p id={`ayuda-descripcion-${sufijo}`} className="mt-1 text-xs text-suave">
            Qué tiene que presentar y dónde lo obtiene. Máximo 500 caracteres.
          </p>

          <fieldset className="mt-4 space-y-2">
            <legend className="text-sm font-medium">Condiciones</legend>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" name="obligatorio" defaultChecked={documento?.obligatorio ?? true} />
              Es obligatorio para inscribirse
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" name="exige_vencimiento" defaultChecked={documento?.exige_vencimiento ?? false} />
              Tiene fecha de vencimiento
            </label>
            {documento && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" name="activo" defaultChecked={documento.activo} />
                Se sigue pidiendo (desmarcar para dejar de pedirlo)
              </label>
            )}
          </fieldset>

          {estado && !estado.ok && (
            <p role="alert" className="mt-3 text-sm text-error">
              {estado.mensaje}
            </p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setAbierto(false)}
              className="rounded-md border border-borde px-4 py-2 text-sm"
            >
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
