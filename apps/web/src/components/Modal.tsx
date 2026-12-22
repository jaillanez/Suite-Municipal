'use client';

import { useEffect, useRef } from 'react';

/**
 * Ventana modal accesible basada en <dialog>. Escape o «Cancelar» la cierran.
 * En pantallas chicas (celular) ocupa toda la pantalla y se desplaza por dentro, para que no se
 * corte ningún campo ni botón.
 */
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
      onClose={(e) => {
        // React propaga el cierre de una ventana abierta adentro de esta: no es el de esta.
        if (e.target === e.currentTarget) alCerrar();
      }}
      aria-labelledby={idTitulo}
      style={{ '--ancho-modal': ancho } as React.CSSProperties}
      className="m-auto w-[min(var(--ancho-modal),calc(100%-2rem))] max-w-none max-h-[calc(100dvh-2rem)] overflow-y-auto overscroll-contain rounded-lg p-0 backdrop:bg-black/30 max-sm:h-dvh max-sm:max-h-dvh max-sm:w-full max-sm:rounded-none"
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
