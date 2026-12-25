'use client';

import { useEffect, useRef } from 'react';

import { sinPrefijo } from './fotos';

const [ANCHO, ALTO] = [640, 280];

/** Lugar para firmar con el dedo. Entrega el dibujo en base64, o vacío si se borró. */
export function Firma({ inicial, alCambiar }: { inicial: string; alCambiar: (png: string) => void }) {
  const lienzo = useRef<HTMLCanvasElement>(null);
  const trazo = useRef<{ x: number; y: number } | null>(null);
  const primera = useRef(inicial);

  useEffect(() => {
    if (!primera.current) return;
    const imagen = new Image();
    imagen.onload = () => lienzo.current?.getContext('2d')?.drawImage(imagen, 0, 0);
    imagen.src = `data:image/png;base64,${primera.current}`;
  }, []);

  function punto(e: React.PointerEvent<HTMLCanvasElement>) {
    // El lienzo se ve más chico o más grande que su tamaño real: sin esta cuenta, el trazo sale corrido.
    const caja = e.currentTarget.getBoundingClientRect();
    return { x: ((e.clientX - caja.left) * ANCHO) / caja.width, y: ((e.clientY - caja.top) * ALTO) / caja.height };
  }

  function dibujar(e: React.PointerEvent<HTMLCanvasElement>) {
    const dibujo = lienzo.current?.getContext('2d');
    if (!dibujo || !trazo.current) return;
    const hasta = punto(e);
    dibujo.strokeStyle = '#111';
    dibujo.lineWidth = 4;
    dibujo.lineCap = 'round';
    dibujo.beginPath();
    dibujo.moveTo(trazo.current.x, trazo.current.y);
    dibujo.lineTo(hasta.x, hasta.y);
    dibujo.stroke();
    trazo.current = hasta;
  }

  function soltar() {
    if (!trazo.current || !lienzo.current) return;
    trazo.current = null;
    alCambiar(sinPrefijo(lienzo.current.toDataURL('image/png')));
  }

  return (
    <div>
      <canvas
        ref={lienzo}
        width={ANCHO}
        height={ALTO}
        role="img"
        aria-label="Lugar para firmar con el dedo"
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          trazo.current = punto(e);
          dibujar(e);
        }}
        onPointerMove={dibujar}
        onPointerUp={soltar}
        onPointerCancel={soltar}
        className="w-full touch-none rounded-md border border-borde bg-white"
      />
      <button
        type="button"
        onClick={() => {
          lienzo.current?.getContext('2d')?.clearRect(0, 0, ANCHO, ALTO);
          alCambiar('');
        }}
        className="mt-1 py-2 text-sm text-marca-700 underline"
      >
        Borrar la firma
      </button>
    </div>
  );
}
