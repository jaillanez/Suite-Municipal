'use client';

import { Pencil, Plus, Trash2 } from 'lucide-react';
import { useActionState, useEffect, useRef, useState } from 'react';

import { EditorNota } from '@/components/EditorNota';
import type { ModeloTextoApi } from '@/lib/asistente';

import { borrarModeloNota, guardarModeloNota, type EstadoDocumento } from './acciones';

function useDialogo(abierto: boolean) {
  const dialogo = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);
  return dialogo;
}

const AYUDA =
  'Lo que el sistema sabe se escribe entre llaves y se completa solo: {expediente}, {asunto}, {oficina} (la que escribe). ' +
  'Lo que hay que completar a mano va entre corchetes, por ejemplo [apellido y nombre] o [nomenclatura catastral]. ' +
  'No escribas datos de personas reales en el modelo.';

/** Agregar (sin `modelo`) o modificar un modelo de la biblioteca de notas, con el editor con formato. */
export function FormularioModeloNota({ modelo }: { modelo?: ModeloTextoApi }) {
  const [abierto, setAbierto] = useState(false);
  const dialogo = useDialogo(abierto);
  const [estado, accion, guardando] = useActionState<EstadoDocumento | null, FormData>(async (anterior, datos) => {
    const r = await guardarModeloNota(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);
  const id = `modelo-nota-${modelo?.clave ?? 'nuevo'}`;
  const tituloDialogo = modelo ? `Modificar «${modelo.titulo}»` : 'Agregar un modelo de nota';

  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        aria-label={modelo ? `Modificar el modelo «${modelo.titulo}»` : undefined}
        className={
          modelo
            ? 'inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white'
        }
      >
        {modelo ? <Pencil aria-hidden className="size-4" /> : <Plus aria-hidden className="size-4" />}
        {modelo ? 'Modificar' : 'Agregar un modelo'}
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
        className="m-auto w-[min(48rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        {abierto && (
          <form action={accion} className="p-5">
            <h2 id={`titulo-${id}`} className="text-lg font-semibold">
              {tituloDialogo}
            </h2>
            {modelo && <input type="hidden" name="clave" value={modelo.clave} />}
            <label htmlFor={`${id}-titulo`} className="mt-4 block text-sm font-medium">
              Nombre del modelo
            </label>
            <input
              id={`${id}-titulo`}
              name="titulo"
              defaultValue={modelo?.titulo ?? ''}
              maxLength={120}
              required
              placeholder="Por ejemplo: Eximición de tasas: dictamen de Asesoría Letrada"
              className="mt-1 w-full rounded-md border border-borde px-3 py-2"
            />
            <p className="mt-4 text-sm font-medium">Texto del modelo</p>
            <EditorNota
              id={`${id}-texto`}
              name="texto"
              etiqueta="Texto del modelo"
              maxLength={4000}
              inicial={
                modelo
                  ? modelo.formato ||
                    modelo.texto
                      .split(/\n\s*\n/)
                      .map((p) => `<p>${p}</p>`)
                      .join('')
                  : ''
              }
            />
            <p className="mt-1 text-xs text-suave">{AYUDA}</p>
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
        )}
      </dialog>
    </>
  );
}

/** Borrar un modelo de la biblioteca, con confirmación. */
export function BorrarModeloNota({ modelo }: { modelo: ModeloTextoApi }) {
  const [abierto, setAbierto] = useState(false);
  const dialogo = useDialogo(abierto);
  const [estado, accion, borrando] = useActionState<EstadoDocumento | null, FormData>(async (anterior, datos) => {
    const r = await borrarModeloNota(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);
  const id = `borrar-modelo-${modelo.clave}`;
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        aria-label={`Borrar el modelo «${modelo.titulo}»`}
        className="inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm text-error hover:bg-fondo"
      >
        <Trash2 aria-hidden className="size-4" />
        Borrar
      </button>
      <dialog
        ref={dialogo}
        onClose={() => setAbierto(false)}
        aria-labelledby={`titulo-${id}`}
        className="m-auto w-[min(28rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        <form action={accion} className="p-5">
          <h2 id={`titulo-${id}`} className="text-lg font-semibold">
            Borrar el modelo
          </h2>
          <input type="hidden" name="clave" value={modelo.clave} />
          <p className="mt-3 text-sm">
            Se borra «{modelo.titulo}» de la lista. Las notas ya escritas con este modelo no cambian.
          </p>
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
              disabled={borrando}
              className="rounded-md bg-error px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {borrando ? 'Borrando…' : 'Borrar'}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
