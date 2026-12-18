'use client';

import { Trash2, Upload } from 'lucide-react';
import { useActionState } from 'react';

import { quitarLogo, subirLogo, type EstadoDocumento } from './acciones';

export interface LogoApi {
  clave: 'notas' | 'decretos' | string;
  cargado: boolean;
  actualizado_por: string | null;
  actualizado_en: string | null;
}

const NOMBRES: Record<string, { titulo: string; ayuda: string }> = {
  notas: {
    titulo: 'Logo de las notas',
    ayuda: 'Va arriba a la izquierda en las notas, pases e informes (por ejemplo, «Rivadavia Cumple»).',
  },
  decretos: {
    titulo: 'Escudo de los decretos',
    ayuda: 'Va centrado, con «Municipalidad de Rivadavia – San Juan» debajo, en las notas que empiezan con «DECRETO».',
  },
};

/** Subir, ver o quitar un logo del membrete. Sin logo, el membrete se arma solo con texto. */
export function FormularioLogo({ logo, version }: { logo: LogoApi; version: string }) {
  const [estado, accion, subiendo] = useActionState<EstadoDocumento | null, FormData>(subirLogo, null);
  const [estadoQuitar, accionQuitar, quitando] = useActionState<EstadoDocumento | null, FormData>(quitarLogo, null);
  const nombre = NOMBRES[logo.clave] ?? { titulo: logo.clave, ayuda: '' };
  const id = `logo-${logo.clave}`;
  const mensaje = estado ?? estadoQuitar;
  return (
    <li className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <p className="font-medium">{nombre.titulo}</p>
        <p className="mt-1 text-sm text-suave">{nombre.ayuda}</p>
        {logo.cargado ? (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element -- imagen privada servida por la ruta propia */}
            <img
              src={`/configuracion/membrete/${logo.clave}?v=${encodeURIComponent(version)}`}
              alt={nombre.titulo}
              className="mt-2 max-h-20 rounded border border-borde bg-white p-1"
            />
            <p className="mt-1 text-xs text-suave">Cargado por {logo.actualizado_por}</p>
          </>
        ) : (
          <p className="mt-2 text-xs text-suave">Sin logo: el membrete sale solo con texto.</p>
        )}
        {mensaje && (
          <p
            role={mensaje.ok ? 'status' : 'alert'}
            className={`mt-2 text-sm ${mensaje.ok ? 'text-exito' : 'text-error'}`}
          >
            {mensaje.mensaje}
          </p>
        )}
      </div>
      <div className="flex shrink-0 flex-col gap-2 sm:items-end">
        <form action={accion} className="flex flex-wrap items-center gap-2">
          <input type="hidden" name="clave" value={logo.clave} />
          <label htmlFor={id} className="sr-only">
            Imagen para {nombre.titulo.toLowerCase()} (PNG o JPG, hasta 2 MB)
          </label>
          <input
            id={id}
            name="imagen"
            type="file"
            accept="image/png,image/jpeg"
            required
            className="max-w-56 text-sm"
          />
          <button
            type="submit"
            disabled={subiendo}
            className="inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
          >
            <Upload aria-hidden className="size-4" />
            {subiendo ? 'Subiendo…' : logo.cargado ? 'Reemplazar' : 'Subir'}
          </button>
        </form>
        {logo.cargado && (
          <form action={accionQuitar}>
            <input type="hidden" name="clave" value={logo.clave} />
            <button
              type="submit"
              disabled={quitando}
              aria-label={`Quitar el ${nombre.titulo.toLowerCase()}`}
              className="inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm text-error hover:bg-fondo"
            >
              <Trash2 aria-hidden className="size-4" />
              Quitar
            </button>
          </form>
        )}
      </div>
    </li>
  );
}
