'use client';

import { LocateFixed } from 'lucide-react';
import { useId, useState } from 'react';

import { CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import type { UbicacionApi } from '@/lib/rentas';

import { Campo } from './Campos';

const ERRORES: Record<number, string> = {
  1: 'El navegador no tiene permiso para usar la ubicación. Permitilo en la configuración del sitio y probá de nuevo.',
  2: 'El equipo no pudo encontrar la ubicación. Podés escribirla.',
  3: 'La ubicación tardó demasiado. Probá de nuevo.',
};

/** Dónde queda: la del equipo que se está usando, o escrita a mano. */
export function Ubicacion({ valor }: { valor?: UbicacionApi }) {
  const id = useId();
  const [punto, setPunto] = useState({ latitud: valor?.latitud ?? '', longitud: valor?.longitud ?? '' });
  const [aviso, setAviso] = useState('');
  const [buscando, setBuscando] = useState(false);

  function usarLaMia() {
    if (!('geolocation' in navigator)) {
      setAviso('Este equipo no informa su ubicación. Podés escribirla.');
      return;
    }
    setBuscando(true);
    setAviso('');
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setPunto({ latitud: coords.latitude.toFixed(6), longitud: coords.longitude.toFixed(6) });
        setAviso(`Se tomó la de este equipo, con un margen de ${Math.round(coords.accuracy)} metros.`);
        setBuscando(false);
      },
      (e) => {
        setAviso(ERRORES[e.code] ?? 'No se pudo tomar la ubicación.');
        setBuscando(false);
      },
      { enableHighAccuracy: true, timeout: 15_000 },
    );
  }

  return (
    <fieldset className="sm:col-span-2">
      <legend className="text-sm font-medium">
        Ubicación <span className="font-normal text-suave">(opcional)</span>
      </legend>
      <div className="mt-2 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={usarLaMia}
          disabled={buscando}
          className={`${CLASE_BOTON_SECUNDARIO} inline-flex items-center gap-2`}
        >
          <LocateFixed aria-hidden className="size-4" />
          {buscando ? 'Buscando…' : 'Usar mi ubicación'}
        </button>
        {(punto.latitud || punto.longitud) && (
          <button
            type="button"
            onClick={() => {
              setPunto({ latitud: '', longitud: '' });
              setAviso('');
            }}
            className={CLASE_BOTON_SECUNDARIO}
          >
            Borrar ubicación
          </button>
        )}
      </div>
      <p aria-live="polite" className="mt-1 text-xs text-suave empty:hidden">
        {aviso}
      </p>
      <div className="mt-2 grid grid-cols-2 gap-4">
        {(['latitud', 'longitud'] as const).map((campo) => (
          <Campo key={campo} id={`${id}-${campo}`} etiqueta={campo === 'latitud' ? 'Latitud' : 'Longitud'}>
            <input
              id={`${id}-${campo}`}
              name={campo}
              value={punto[campo]}
              onChange={(e) => setPunto((p) => ({ ...p, [campo]: e.target.value }))}
              maxLength={12}
              inputMode="text"
              autoComplete="off"
              placeholder={campo === 'latitud' ? '-31,537500' : '-68,598000'}
              className={CLASE_CAMPO}
            />
          </Campo>
        ))}
      </div>
    </fieldset>
  );
}
