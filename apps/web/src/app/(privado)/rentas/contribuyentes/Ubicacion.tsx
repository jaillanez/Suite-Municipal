'use client';

import { LocateFixed, MapPin } from 'lucide-react';
import { useId, useState } from 'react';

import { Mapa, type Punto, useHayMapa } from '@/components/Mapa';
import { CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import type { UbicacionApi } from '@/lib/rentas';

import { Campo } from './Campos';

const ERRORES: Record<number, string> = {
  1: 'El navegador no tiene permiso para usar la ubicación. Permitilo en la configuración del sitio y probá de nuevo.',
  2: 'El equipo no pudo encontrar la ubicación. Podés escribirla.',
  3: 'La ubicación tardó demasiado. Probá de nuevo.',
};

/** El punto escrito, si se entiende; con coma o con punto. */
function leerPunto(p: { latitud: string; longitud: string }): Punto | null {
  const numero = (t: string) => (t.trim() ? Number(t.trim().replace(',', '.')) : NaN);
  const [lat, lng] = [numero(p.latitud), numero(p.longitud)];
  return Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? { lat, lng } : null;
}

/** Dónde queda: la del equipo que se está usando, marcada en el mapa (si está configurado) o escrita. */
export function Ubicacion({ valor }: { valor?: UbicacionApi }) {
  const id = useId();
  const [punto, setPunto] = useState({ latitud: valor?.latitud ?? '', longitud: valor?.longitud ?? '' });
  const [aviso, setAviso] = useState('');
  const [buscando, setBuscando] = useState(false);
  const hayMapa = useHayMapa();
  const [mapa, setMapa] = useState(false);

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
        {hayMapa && (
          <button
            type="button"
            aria-expanded={mapa}
            onClick={() => setMapa(!mapa)}
            className={`${CLASE_BOTON_SECUNDARIO} inline-flex items-center gap-2`}
          >
            <MapPin aria-hidden className="size-4" />
            {mapa ? 'Cerrar el mapa' : 'Marcar en el mapa'}
          </button>
        )}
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
      {mapa && (
        <div className="mt-2">
          <Mapa
            punto={leerPunto(punto)}
            alMarcar={(p) => {
              setPunto({ latitud: p.lat.toFixed(6), longitud: p.lng.toFixed(6) });
              setAviso('');
            }}
          />
          <p className="mt-1 text-xs text-suave">Tocá el lugar. Después podés arrastrar la marca.</p>
        </div>
      )}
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
