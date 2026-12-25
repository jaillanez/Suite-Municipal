'use client';

import { Paperclip } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

type Props = Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type' | 'value' | 'defaultValue' | 'title'> & {
  /** Texto del botón, si no es «Elegir archivo» (por ejemplo, «Sacar foto»). */
  boton?: string;
  /** Solo el botón, cuando el archivo se sube al elegirlo y su nombre se ve en otro lado. */
  soloBoton?: boolean;
};

/**
 * Campo para adjuntar un archivo. El del navegador escribe su botón en el idioma del equipo («Choose
 * File»); acá el botón es nuestro y el campo real queda encima, transparente: se puede hacer clic,
 * arrastrar un archivo o usar el teclado como siempre.
 */
export function CampoArchivo({ className = '', onChange, multiple, boton, soloBoton = false, ...resto }: Props) {
  const campo = useRef<HTMLInputElement>(null);
  const [nombres, setNombres] = useState<string[]>([]);

  useEffect(() => {
    const form = campo.current?.form;
    if (!form) return;
    const alVaciar = () => setNombres([]);
    form.addEventListener('reset', alVaciar);
    return () => form.removeEventListener('reset', alVaciar);
  }, []);

  const elegir = boton ?? (multiple ? 'Elegir archivos' : 'Elegir archivo');
  const texto = nombres.length ? nombres.join(', ') : 'Ningún archivo elegido';
  return (
    <span
      className={`relative flex items-center gap-2 rounded-md border border-borde bg-white p-1.5 text-sm font-normal focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-marca-600 hover:bg-fondo ${soloBoton ? 'shrink-0' : 'mt-1 w-full'} ${className}`}
    >
      <span
        aria-hidden
        className="inline-flex shrink-0 items-center gap-1.5 rounded border border-borde bg-fondo px-2.5 py-1 font-medium"
      >
        <Paperclip className="size-4" />
        {elegir}
      </span>
      {!soloBoton && (
        <span aria-live="polite" className={`min-w-0 break-words ${nombres.length ? '' : 'text-suave'}`}>
          {texto}
        </span>
      )}
      <input
        {...resto}
        ref={campo}
        type="file"
        multiple={multiple}
        // Sin `title`, al pasar el mouse el navegador muestra su propio texto en su idioma.
        title={nombres.length ? texto : elegir}
        onChange={(e) => {
          setNombres(Array.from(e.target.files ?? [], (a) => a.name));
          onChange?.(e);
        }}
        className="absolute inset-0 size-full cursor-pointer opacity-0"
      />
    </span>
  );
}
