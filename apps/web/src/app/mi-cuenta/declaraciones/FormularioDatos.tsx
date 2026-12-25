'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition, type FormEvent } from 'react';

import { CamposDeclaracion } from '@/components/declaraciones/CamposDeclaracion';
import type { DatosDdjjApi, EjercicioDdjjApi, ListasDdjjApi } from '@/lib/declaraciones';

import { corregirDeclaracion, empezarDeclaracion } from '../acciones';
import { BOTON, TARJETA } from '../Piezas';

export function FormularioDatos({
  id,
  ejercicio,
  listas,
  valores,
}: {
  /** Sin id, es una declaración nueva. */
  id?: string;
  ejercicio: EjercicioDdjjApi;
  listas: ListasDdjjApi;
  valores?: Partial<DatosDdjjApi>;
}) {
  const [error, setError] = useState('');
  const [guardando, iniciar] = useTransition();
  const router = useRouter();

  function alEnviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    iniciar(async () => {
      const r = id ? await corregirDeclaracion(id, datos) : await empezarDeclaracion(ejercicio.anio, datos);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok && r.ir) router.push(r.ir);
    });
  }

  return (
    <form onSubmit={alEnviar} className={`mt-5 ${TARJETA}`}>
      <CamposDeclaracion ejercicio={ejercicio} listas={listas} valores={valores} />
      {error && (
        <p role="alert" className="mt-5 text-sm text-error">
          {error}
        </p>
      )}
      <div className="mt-6 flex justify-end">
        <button type="submit" disabled={guardando} className={`${BOTON} max-sm:w-full`}>
          {guardando ? 'Guardando…' : 'Guardar y seguir'}
        </button>
      </div>
    </form>
  );
}
