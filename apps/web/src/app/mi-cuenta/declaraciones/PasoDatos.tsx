'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, useTransition, type FormEvent } from 'react';

import { CamposComercio, CamposDeclarado, CamposFirmante } from '@/components/declaraciones/CamposDeclaracion';
import type { DatosDdjjApi, EjercicioDdjjApi, ListasDdjjApi, ParteDdjj } from '@/lib/declaraciones';

import { empezarDeclaracion, guardarPaso } from '../acciones';
import { BOTON, BOTON_SECUNDARIO } from '../Piezas';

/** Un paso de datos: al seguir queda guardado. */
export function PasoDatos({
  id,
  parte,
  ejercicio,
  listas,
  valores,
  atras,
}: {
  /** Sin id, es una declaración nueva. */
  id?: string;
  parte: ParteDdjj;
  ejercicio: EjercicioDdjjApi;
  listas: ListasDdjjApi;
  valores?: DatosDdjjApi;
  atras: string;
}) {
  const [error, setError] = useState('');
  const [guardando, iniciar] = useTransition();
  const router = useRouter();

  function alEnviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    iniciar(async () => {
      const r = id ? await guardarPaso(id, parte, datos) : await empezarDeclaracion(ejercicio.anio, datos);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok && r.ir) {
        // La empezada reemplaza a «nueva» en el historial: volver atrás no carga otra.
        if (id) router.push(r.ir);
        else router.replace(r.ir);
      }
    });
  }

  return (
    <form onSubmit={alEnviar} onChange={() => setError('')} className="mt-3">
      {parte === 'comercio' && <CamposComercio valores={valores} />}
      {parte === 'declarado' && <CamposDeclarado ejercicio={ejercicio} listas={listas} valores={valores} />}
      {parte === 'firmante' && <CamposFirmante listas={listas} valores={valores} />}
      {error && (
        <p role="alert" className="mt-4 text-sm text-error">
          {error}
        </p>
      )}
      <div className="mt-5 flex justify-between gap-3">
        <Link href={atras} className={BOTON_SECUNDARIO}>
          Atrás
        </Link>
        <button type="submit" disabled={guardando} className={BOTON}>
          {guardando ? 'Guardando…' : 'Guardar y seguir'}
        </button>
      </div>
    </form>
  );
}
