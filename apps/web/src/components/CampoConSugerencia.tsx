'use client';

import { useEffect, useRef, useState } from 'react';

/**
 * Área de texto con una sugerencia en gris, como el autocompletado de un chat: mientras lo escrito
 * coincide con el comienzo de la sugerencia, el resto se ve en gris detrás del cursor. Con Tab (o el
 * botón «Usar el texto sugerido», pensado para el celular) la sugerencia queda escrita y se puede
 * editar. Si se escribe otra cosa, la sugerencia desaparece. Lo que se envía es solo lo escrito.
 *
 * El campo no es controlado: el dictado y el asistente de IA escriben en él directamente y avisan
 * con un evento `input`, que este componente escucha.
 */
export function CampoConSugerencia({
  id,
  name,
  sugerencia,
  rows = 6,
  minLength,
  maxLength,
  required,
  placeholder,
}: {
  id: string;
  name: string;
  sugerencia: string;
  rows?: number;
  minLength?: number;
  maxLength?: number;
  required?: boolean;
  placeholder?: string;
}) {
  const [valor, setValor] = useState('');
  const campo = useRef<HTMLTextAreaElement>(null);
  const fondo = useRef<HTMLDivElement>(null);

  // El dictado y la IA escriben con `el.value = …` y disparan `input`: así se entera el componente.
  useEffect(() => {
    const el = campo.current;
    if (!el) return;
    const leer = () => setValor(el.value);
    el.addEventListener('input', leer);
    return () => el.removeEventListener('input', leer);
  }, []);

  const resto = sugerencia && sugerencia !== valor && sugerencia.startsWith(valor) ? sugerencia.slice(valor.length) : '';

  function usar() {
    const el = campo.current;
    if (!el || !resto) return;
    el.value = sugerencia;
    setValor(sugerencia);
    el.focus();
    el.setSelectionRange(sugerencia.length, sugerencia.length);
  }

  // Misma caja para el campo y el texto gris de atrás, para que las líneas coincidan.
  const caja = 'w-full rounded-md border px-3 py-2 text-base leading-6 whitespace-pre-wrap break-words';

  return (
    <div>
      <div className="relative mt-1 rounded-md bg-white">
        <div ref={fondo} aria-hidden className={`${caja} pointer-events-none absolute inset-0 overflow-hidden border-transparent`}>
          <span className="text-transparent">{valor}</span>
          <span className="text-gray-400">{resto}</span>
        </div>
        <textarea
          ref={campo}
          id={id}
          name={name}
          rows={rows}
          minLength={minLength}
          maxLength={maxLength}
          required={required}
          placeholder={resto && !valor ? undefined : placeholder}
          aria-describedby={resto ? `${id}-sugerencia` : undefined}
          onKeyDown={(e) => {
            if (e.key === 'Tab' && !e.shiftKey && resto) {
              e.preventDefault();
              usar();
            }
          }}
          onScroll={(e) => {
            if (fondo.current) fondo.current.scrollTop = e.currentTarget.scrollTop;
          }}
          className={`${caja} relative block border-borde bg-transparent`}
        />
      </div>
      {resto && (
        <p id={`${id}-sugerencia`} className="mt-1 flex flex-wrap items-center gap-2 text-xs text-suave">
          <span>Texto sugerido en gris: apretá Tab (o el botón) para usarlo y después editalo.</span>
          <button type="button" onClick={usar} className="rounded border border-borde px-2 py-0.5 text-marca-700 hover:bg-fondo">
            Usar el texto sugerido
          </button>
        </p>
      )}
    </div>
  );
}
