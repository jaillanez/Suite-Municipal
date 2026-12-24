'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { abrirFicha } from '../acciones';

/** El nombre de una persona o empresa, que abre su ficha. */
export function AbrirFicha({ documento, nombre }: { documento: string; nombre: string }) {
  const router = useRouter();
  const [error, setError] = useState('');
  const [abriendo, abrir] = useTransition();
  return (
    <>
      <button
        type="button"
        disabled={abriendo}
        onClick={() =>
          abrir(async () => {
            const r = await abrirFicha(documento);
            if (r.ok) router.push(`/rentas/contribuyentes/personas/${r.id}`);
            else setError(r.mensaje);
          })
        }
        className="text-left font-medium text-marca-700 underline disabled:opacity-60"
      >
        {nombre || 'Sin nombre cargado'}
      </button>
      {error && (
        <p role="alert" className="text-error">
          {error}
        </p>
      )}
    </>
  );
}
