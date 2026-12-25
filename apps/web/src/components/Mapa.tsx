'use client';

import 'leaflet/dist/leaflet.css';

import type { Map as MapaLeaflet, Marker } from 'leaflet';
import { createContext, useContext, useEffect, useRef, useState } from 'react';

/** Dirección de las imágenes del mapa ({z}/{x}/{y}); vacía, 1908 no muestra mapas. */
const Imagenes = createContext('');

export function ProveedorMapa({ imagenes, children }: { imagenes: string; children: React.ReactNode }) {
  return <Imagenes.Provider value={imagenes}>{children}</Imagenes.Provider>;
}

export function useHayMapa(): boolean {
  return useContext(Imagenes) !== '';
}

export interface Punto {
  lat: number;
  lng: number;
}

const CENTRO: Punto = { lat: -31.5375, lng: -68.598 }; // Rivadavia, el mismo de suite-tarjeta
const PIN =
  '<svg aria-hidden="true" width="32" height="32" viewBox="0 0 24 24" fill="white" stroke="#1f5d99" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg>';

/**
 * Mapa para ver un punto y, con `alMarcar`, marcarlo o moverlo. Pide las imágenes al servicio
 * configurado: ese servicio ve la dirección de internet de quien mira, el sitio y la zona, nunca de
 * quién es. Por eso se abre recién cuando alguien lo pide.
 */
export function Mapa({ punto, alMarcar }: { punto: Punto | null; alMarcar?: (p: Punto) => void }) {
  const imagenes = useContext(Imagenes);
  const caja = useRef<HTMLDivElement>(null);
  const mapa = useRef<MapaLeaflet | null>(null);
  const pin = useRef<Marker | null>(null);
  const marcar = useRef(alMarcar);
  const [listo, setListo] = useState(false);
  const [falla, setFalla] = useState(false);
  const inicial = useRef(punto);

  useEffect(() => {
    marcar.current = alMarcar;
  });

  useEffect(() => {
    let cancelado = false;
    void import('leaflet').then((L) => {
      if (cancelado || !caja.current) return;
      const m = L.map(caja.current).setView(inicial.current ?? CENTRO, inicial.current ? 17 : 14);
      mapa.current = m;
      L.tileLayer(imagenes, {
        maxZoom: 19,
        attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
      })
        .on('tileerror', () => setFalla(true))
        .addTo(m);
      if (marcar.current) m.on('click', (e) => marcar.current?.(e.latlng.wrap()));
      setListo(true);
    });
    return () => {
      cancelado = true;
      mapa.current?.remove();
      mapa.current = null;
      pin.current = null;
    };
  }, [imagenes]);

  const lat = punto?.lat;
  const lng = punto?.lng;
  useEffect(() => {
    const m = mapa.current;
    if (!listo || !m) return;
    if (lat === undefined || lng === undefined) {
      pin.current?.remove();
      pin.current = null;
      return;
    }
    void import('leaflet').then((L) => {
      if (mapa.current !== m) return;
      if (pin.current) {
        pin.current.setLatLng([lat, lng]);
      } else {
        const icono = L.divIcon({ className: '', html: PIN, iconSize: [32, 32], iconAnchor: [16, 32] });
        pin.current = L.marker([lat, lng], { icon: icono, draggable: !!marcar.current, title: 'Ubicación' }).addTo(m);
        pin.current.on('dragend', (e) => marcar.current?.((e.target as Marker).getLatLng()));
      }
      if (!m.getBounds().contains([lat, lng])) m.setView([lat, lng], 17);
    });
  }, [listo, lat, lng]);

  return (
    <div>
      <div
        ref={caja}
        role="region"
        aria-label={alMarcar ? 'Mapa para marcar la ubicación' : 'Mapa con la ubicación'}
        className="isolate h-72 w-full rounded-md border border-borde"
      />
      {falla && (
        <p role="alert" className="mt-1 text-sm text-error">
          No se pudieron cargar las imágenes del mapa.{alMarcar && ' Podés usar tu ubicación o escribirla.'}
        </p>
      )}
    </div>
  );
}
