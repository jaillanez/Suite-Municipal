'use client';

import { useEffect, useRef } from 'react';

/** Ventana modal accesible basada en <dialog>. Escape o «Cancelar» la cierran. */
export function Modal({
  abierto,
  alCerrar,
  titulo,
  idTitulo,
  ancho = '32rem',
  children,
}: {
  abierto: boolean;
  alCerrar: () => void;
  titulo: string;
  idTitulo: string;
  ancho?: string;
  children: React.ReactNode;
}) {
  const dialogo = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);
  return (
    <dialog
      ref={dialogo}
      onClose={alCerrar}
      aria-labelledby={idTitulo}
      style={{ width: `min(${ancho}, calc(100% - 2rem))` }}
      className="m-auto rounded-lg p-0 backdrop:bg-black/30"
    >
      <div className="p-5">
        <h2 id={idTitulo} className="text-lg font-semibold">
          {titulo}
        </h2>
        {abierto && children}
      </div>
    </dialog>
  );
}

export const CLASE_CAMPO = 'mt-1 w-full rounded-md border border-borde bg-white px-3 py-2';
export const CLASE_BOTON_PRINCIPAL =
  'rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60';
export const CLASE_BOTON_SECUNDARIO = 'rounded-md border border-borde px-4 py-2 text-sm';
