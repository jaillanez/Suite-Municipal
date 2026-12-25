'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition, type FormEvent } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { CamposDeclaracion } from '@/components/declaraciones/CamposDeclaracion';
import { CLASE_BOTON_PRINCIPAL } from '@/lib/clases';
import type { EjercicioDdjjApi, ListasDdjjApi } from '@/lib/declaraciones';

import { cargarEnPapel } from '../acciones';

export function CargaEnPapel({
  ejercicio,
  listas,
  maxMb,
  hoy,
}: {
  ejercicio: EjercicioDdjjApi;
  listas: ListasDdjjApi;
  maxMb: number;
  hoy: string;
}) {
  const [error, setError] = useState('');
  const [guardando, iniciar] = useTransition();
  const router = useRouter();
  const obligatorio = (papel: string) =>
    papel === 'constancia' || papel === 'firmada' || (papel === 'iva' && ejercicio.iva_obligatoria);

  function alEnviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    for (const valor of datos.values()) {
      if (valor instanceof File && valor.size > maxMb * 1024 * 1024) {
        setError(`«${valor.name}» supera ${maxMb} MB.`);
        return;
      }
    }
    iniciar(async () => {
      const r = await cargarEnPapel(datos);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok && r.id) router.push(`/comercio/ddjj/${r.id}`);
    });
  }

  return (
    <form onSubmit={alEnviar} className="mt-3 rounded-md border border-borde bg-white p-4">
      <input type="hidden" name="ejercicio" value={ejercicio.anio} />
      <div className="mb-6 max-w-56">
        <label htmlFor="recibida" className="text-sm font-medium">
          Día en que la trajeron
        </label>
        <CampoFecha id="recibida" name="recibida_el" defaultValue={hoy} max={hoy} required />
      </div>
      <CamposDeclaracion ejercicio={ejercicio} listas={listas} enPapel />
      <fieldset className="mt-6">
        <legend className="font-semibold">Papeles</legend>
        <p className="text-sm text-suave">PDF o foto de hasta {maxMb} MB cada uno.</p>
        {listas.papeles.map((p) => (
          <div key={p.valor} className="mt-3">
            <label htmlFor={`p-${p.valor}`} className="text-sm font-medium">
              {p.etiqueta}
              {!obligatorio(p.valor) && <span className="font-normal text-suave"> (opcional)</span>}
            </label>
            <CampoArchivo
              id={`p-${p.valor}`}
              name={`papel:${p.valor}`}
              required={obligatorio(p.valor)}
              accept="application/pdf,image/jpeg,image/png,image/webp"
            />
          </div>
        ))}
      </fieldset>
      {error && (
        <p role="alert" className="mt-4 text-sm text-error">
          {error}
        </p>
      )}
      <div className="mt-5 flex justify-end">
        <button type="submit" disabled={guardando} className={CLASE_BOTON_PRINCIPAL}>
          {guardando ? 'Guardando…' : 'Cargar la declaración'}
        </button>
      </div>
    </form>
  );
}
