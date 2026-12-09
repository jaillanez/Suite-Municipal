'use client';

import { Eye, EyeOff, LogIn } from 'lucide-react';
import { useActionState, useState } from 'react';

import { ingresar, type EstadoIngreso } from './acciones';

export function FormularioIngreso({ volver, recuperarUrl }: { volver: string; recuperarUrl: string }) {
  const [estado, accion, enviando] = useActionState<EstadoIngreso | null, FormData>(ingresar, null);
  const [verClave, setVerClave] = useState(false);

  return (
    <form action={accion} className="mt-6 space-y-4" noValidate>
      <input type="hidden" name="volver" value={volver} />
      <div>
        <label htmlFor="dni" className="block text-sm font-medium">
          DNI
        </label>
        <input
          id="dni"
          name="dni"
          inputMode="numeric"
          autoComplete="username"
          required
          maxLength={12}
          defaultValue={estado?.dni ?? ''}
          placeholder="Por ejemplo 20123456"
          className="mt-1 w-full rounded-md border border-borde px-3 py-2"
        />
      </div>
      <div>
        <label htmlFor="password" className="block text-sm font-medium">
          Contraseña
        </label>
        <div className="mt-1 flex rounded-md border border-borde focus-within:ring-2 focus-within:ring-marca-600">
          <input
            id="password"
            name="password"
            type={verClave ? 'text' : 'password'}
            autoComplete="current-password"
            required
            maxLength={200}
            className="w-full rounded-l-md px-3 py-2 outline-none"
          />
          <button
            type="button"
            id="ver-clave"
            onClick={() => setVerClave((v) => !v)}
            aria-label={verClave ? 'Ocultar la contraseña' : 'Mostrar la contraseña'}
            aria-pressed={verClave}
            className="inline-flex items-center gap-1 rounded-r-md border-l border-borde px-3 text-sm text-suave hover:bg-fondo"
          >
            {verClave ? <EyeOff aria-hidden className="size-4" /> : <Eye aria-hidden className="size-4" />}
            {verClave ? 'Ocultar' : 'Mostrar'}
          </button>
        </div>
      </div>
      {estado?.mensaje && (
        <p role="alert" className="rounded-md border border-error/30 bg-error/5 px-3 py-2 text-sm text-error">
          {estado.mensaje}
        </p>
      )}
      <button
        type="submit"
        id="ingresar"
        disabled={enviando}
        className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-marca-600 px-4 py-2.5 font-medium text-white hover:bg-marca-700 disabled:opacity-60"
      >
        <LogIn aria-hidden className="size-4" />
        {enviando ? 'Comprobando…' : 'Ingresar'}
      </button>
      <p className="text-center text-sm">
        <a href={recuperarUrl} className="text-marca-700 underline" rel="noopener">
          ¿Olvidaste tu contraseña?
        </a>
        <span className="block text-xs text-suave">Se cambia en Riva+ y sirve para los dos sistemas.</span>
      </p>
    </form>
  );
}
