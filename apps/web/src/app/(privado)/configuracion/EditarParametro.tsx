'use client';

import { Pencil } from 'lucide-react';
import { useActionState, useEffect, useRef, useState } from 'react';

import { guardarParametro, type EstadoFormulario } from './acciones';

interface Props {
  clave: string;
  etiqueta: string;
  ayuda: string;
  valor: string;
  largoMaximo: number;
}

export function EditarParametro({ clave, etiqueta, ayuda, valor, largoMaximo }: Props) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoFormulario | null, FormData>(
    async (anterior, datos) => {
      const resultado = await guardarParametro(anterior, datos);
      if (resultado.ok) setAbierto(false);
      return resultado;
    },
    null,
  );

  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);

  const idCampo = `valor-${clave}`;
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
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
        aria-labelledby={`titulo-${clave}`}
        className="m-auto w-[min(32rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        <form action={accion} className="p-5">
          <h2 id={`titulo-${clave}`} className="text-lg font-semibold">
            Modificar {etiqueta.toLowerCase()}
          </h2>
          <input type="hidden" name="clave" value={clave} />
          <label htmlFor={idCampo} className="mt-4 block text-sm font-medium">
            {etiqueta}
          </label>
          <input
            id={idCampo}
            name="valor"
            defaultValue={estado && !estado.ok ? estado.valor : valor}
            required
            maxLength={largoMaximo}
            aria-describedby={`ayuda-${clave}`}
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />
          <p id={`ayuda-${clave}`} className="mt-1 text-xs text-suave">
            {ayuda} Máximo {largoMaximo} caracteres.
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
