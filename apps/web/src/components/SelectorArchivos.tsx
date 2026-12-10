'use client';

import { Camera, Paperclip, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { tamanoLegible } from '@/lib/expedientes';

/**
 * Elegir archivos del equipo o sacar una foto con la cámara (en el celular abre la cámara trasera;
 * en la computadora el navegador ofrece elegir una imagen). Lo elegido se suma a una lista visible,
 * donde se puede quitar cada archivo, y viaja en el formulario con el nombre `nombre`.
 *
 * Los dos botones usan sus propios campos sin nombre; la lista se copia a un campo oculto, que es el
 * único que se envía. Los controles de cantidad y tamaño los vuelve a hacer el servidor.
 */
export function SelectorArchivos({
  id,
  nombre,
  aceptar,
  ayuda,
}: {
  id: string;
  nombre: string;
  aceptar: string;
  ayuda: string;
}) {
  const [archivos, setArchivos] = useState<File[]>([]);
  const elegir = useRef<HTMLInputElement>(null);
  const camara = useRef<HTMLInputElement>(null);
  const enviado = useRef<HTMLInputElement>(null);

  // El campo que se envía refleja siempre la lista visible.
  useEffect(() => {
    if (!enviado.current) return;
    const dt = new DataTransfer();
    archivos.forEach((a) => dt.items.add(a));
    enviado.current.files = dt.files;
  }, [archivos]);

  function sumar(e: React.ChangeEvent<HTMLInputElement>) {
    const nuevos = Array.from(e.target.files ?? []);
    e.target.value = ''; // permite volver a elegir el mismo archivo o sacar otra foto
    if (nuevos.length === 0) return;
    setArchivos((actuales) => {
      const claves = new Set(actuales.map((a) => `${a.name}|${a.size}|${a.lastModified}`));
      return [...actuales, ...nuevos.filter((a) => !claves.has(`${a.name}|${a.size}|${a.lastModified}`))];
    });
  }

  const boton =
    'inline-flex items-center gap-2 rounded-md border border-borde bg-white px-3 py-2 text-sm font-medium hover:bg-fondo';

  return (
    <div className="mt-1">
      <div className="flex flex-wrap gap-2">
        <button type="button" id={id} className={boton} onClick={() => elegir.current?.click()} aria-describedby={`${id}-ayuda`}>
          <Paperclip aria-hidden className="size-4" />
          Subir archivos
        </button>
        <button type="button" className={boton} onClick={() => camara.current?.click()}>
          <Camera aria-hidden className="size-4" />
          Sacar foto
        </button>
      </div>
      <input ref={elegir} type="file" multiple accept={aceptar} className="hidden" tabIndex={-1} aria-hidden onChange={sumar} />
      <input
        ref={camara}
        type="file"
        accept="image/jpeg,image/png"
        capture="environment"
        className="hidden"
        tabIndex={-1}
        aria-hidden
        onChange={sumar}
      />
      <input ref={enviado} type="file" name={nombre} multiple className="hidden" tabIndex={-1} aria-hidden />
      {archivos.length > 0 && (
        <ul aria-label="Archivos elegidos" className="mt-2 space-y-1">
          {archivos.map((a, i) => (
            <li
              key={`${a.name}-${a.size}-${a.lastModified}`}
              className="flex items-center justify-between gap-2 rounded-md border border-borde px-2 py-1 text-sm"
            >
              <span className="min-w-0 truncate">
                {a.name} <span className="text-xs text-suave">({tamanoLegible(a.size)})</span>
              </span>
              <button
                type="button"
                className="rounded p-1 text-suave hover:bg-fondo hover:text-error"
                aria-label={`Quitar ${a.name}`}
                onClick={() => setArchivos((actuales) => actuales.filter((_, j) => j !== i))}
              >
                <X aria-hidden className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <p id={`${id}-ayuda`} className="mt-1 text-xs text-suave">
        {ayuda}
      </p>
    </div>
  );
}
