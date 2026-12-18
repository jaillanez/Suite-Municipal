'use client';

import { Search } from 'lucide-react';
import { useId, useMemo, useState } from 'react';

import { buscarModelos, type ModeloBuscable } from '@/lib/modelosNota';

/**
 * Buscador de modelos de nota: se escribe y aparecen los que coinciden, aunque haya errores de
 * ortografía. Con las flechas y Enter, o tocando uno, se elige.
 */
export function BuscadorModelos<T extends ModeloBuscable>({
  id,
  modelos,
  alElegir,
  etiqueta = 'Buscar otro modelo',
}: {
  id: string;
  modelos: T[];
  alElegir: (modelo: T) => void;
  etiqueta?: string;
}) {
  const [consulta, setConsulta] = useState('');
  const [abierto, setAbierto] = useState(false);
  const [activo, setActivo] = useState(0);
  const lista = `${id}-lista`;
  const base = useId();
  const resultados = useMemo(() => buscarModelos(consulta, modelos), [consulta, modelos]);

  const elegir = (m: T) => {
    alElegir(m);
    setConsulta('');
    setAbierto(false);
    setActivo(0);
  };

  return (
    <div className="relative">
      <label htmlFor={id} className="sr-only">
        {etiqueta}
      </label>
      <div className="flex items-center gap-2 rounded-md border border-borde bg-white px-2 focus-within:border-marca-600">
        <Search className="size-4 shrink-0 text-suave" aria-hidden />
        <input
          id={id}
          type="text"
          role="combobox"
          autoComplete="off"
          aria-expanded={abierto}
          aria-controls={lista}
          aria-autocomplete="list"
          aria-activedescendant={abierto && resultados[activo] ? `${base}-${activo}` : undefined}
          value={consulta}
          placeholder={`${etiqueta} (por ejemplo: dictamen, decreto, eximición)`}
          onChange={(e) => {
            setConsulta(e.target.value);
            setAbierto(true);
            setActivo(0);
          }}
          onClick={() => setAbierto(true)}
          onBlur={() => setTimeout(() => setAbierto(false), 150)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setAbierto(true);
              setActivo((a) => Math.min(a + 1, resultados.length - 1));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setActivo((a) => Math.max(a - 1, 0));
            } else if (e.key === 'Enter') {
              // Enter elige el modelo: no manda el formulario.
              e.preventDefault();
              if (abierto && resultados[activo]) elegir(resultados[activo]);
            } else if (e.key === 'Escape' && abierto) {
              e.preventDefault();
              e.stopPropagation();
              setAbierto(false);
            }
          }}
          className="w-full bg-transparent py-1.5 text-sm focus:outline-none"
        />
      </div>
      {abierto && (
        <ul
          id={lista}
          role="listbox"
          aria-label="Modelos de nota"
          className="absolute z-20 mt-1 max-h-72 w-full overflow-auto rounded-md border border-borde bg-white py-1 text-sm shadow-lg"
        >
          {resultados.length === 0 ? (
            <li className="px-3 py-2 text-suave">No hay modelos con esas palabras. Probá con otras.</li>
          ) : (
            resultados.map((m, i) => (
              <li
                key={m.clave}
                id={`${base}-${i}`}
                role="option"
                aria-selected={i === activo}
                onMouseDown={(e) => {
                  e.preventDefault();
                  elegir(m);
                }}
                onMouseEnter={() => setActivo(i)}
                className={`cursor-pointer px-3 py-2 ${i === activo ? 'bg-marca-50 text-marca-900' : ''}`}
              >
                {m.titulo}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}
