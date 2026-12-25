'use client';

import { useId, useState } from 'react';

import { Mapa, useHayMapa } from '@/components/Mapa';
import { CLASE_BOTON_PRINCIPAL, Modal } from '@/components/Modal';

import { lugar } from './lugar';

/** Las coordenadas, que abren el mapa si está configurado. */
export function VerEnMapa({ latitud, longitud }: { latitud: string; longitud: string }) {
  const hay = useHayMapa();
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  const texto = lugar({ latitud, longitud });
  if (!hay) return texto;
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className="text-left text-marca-700 underline">
        {texto}
        <span className="sr-only"> (ver en el mapa)</span>
      </button>
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo={id} titulo="Ubicación" ancho="44rem">
        <div className="mt-3">
          <Mapa punto={{ lat: Number(latitud), lng: Number(longitud) }} />
        </div>
        <div className="mt-4 flex justify-end">
          <button type="button" onClick={() => setAbierto(false)} className={CLASE_BOTON_PRINCIPAL}>
            Cerrar
          </button>
        </div>
      </Modal>
    </>
  );
}
