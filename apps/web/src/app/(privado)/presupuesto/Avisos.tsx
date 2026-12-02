'use client';

import { CheckCircle2, X } from 'lucide-react';
import { createContext, useCallback, useContext, useState } from 'react';

/** Aviso de éxito del módulo. Vive en el layout para que no desaparezca cuando, al guardar, la
 * lista se vuelve a dibujar y el botón que lo disparó deja de existir. */
const Contexto = createContext<(mensaje: string) => void>(() => {});

export function useAviso(): (mensaje: string) => void {
  return useContext(Contexto);
}

export function Avisos({ children }: { children: React.ReactNode }) {
  const [mensaje, setMensaje] = useState<string | null>(null);
  const avisar = useCallback((m: string) => setMensaje(m), []);
  return (
    <Contexto.Provider value={avisar}>
      <div aria-live="polite">
        {mensaje && (
          <p
            role="status"
            className="mt-4 flex items-start justify-between gap-3 rounded-md border border-exito/30 bg-green-50 px-3 py-2 text-sm text-exito"
          >
            <span className="flex items-center gap-2">
              <CheckCircle2 aria-hidden className="size-4 shrink-0" />
              {mensaje}
            </span>
            <button type="button" onClick={() => setMensaje(null)} className="shrink-0" aria-label="Cerrar aviso">
              <X aria-hidden className="size-4" />
            </button>
          </p>
        )}
      </div>
      {children}
    </Contexto.Provider>
  );
}
