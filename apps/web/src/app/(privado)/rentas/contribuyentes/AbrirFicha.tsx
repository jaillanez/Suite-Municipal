'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { abrirFicha } from '../acciones';
import { useBase } from './EnlaceRegistro';

/** El nombre de una persona o empresa, que abre su ficha en la pestaña `ver`. */
export function AbrirFicha({ documento, nombre, ver }: { documento: string; nombre: string; ver?: string }) {
  const router = useRouter();
  const base = useBase();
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
            if (r.ok) router.push(`${base}/personas/${r.id}${ver ? `?ver=${ver}` : ''}`);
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
