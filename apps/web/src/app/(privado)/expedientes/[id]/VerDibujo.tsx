'use client';

import { useState } from 'react';

import type { FlujoExpedienteApi, OficinaApi } from '@/lib/expedientes';

import { Lienzo } from '../flujos/Lienzo';

/** Botón para ver el recorrido dibujado del expediente, con el paso actual resaltado. */
export function VerDibujo({ flujo, oficinas }: { flujo: FlujoExpedienteApi; oficinas: OficinaApi[] }) {
  const [abierto, setAbierto] = useState(false);
  if (!flujo.dibujo) return null;
  const estados = Object.fromEntries(flujo.pasos.map((p) => [p.orden, p.estado]));
  // En el expediente se sabe qué oficina inició: se muestra en lugar de «Oficina que inicia».
  const oficinaDe = new Map(flujo.pasos.map((p) => [p.orden, p.oficina]));
  const dibujo = {
    ...flujo.dibujo,
    nodos: flujo.dibujo.nodos.map((n) =>
      n.clase === 'paso' && n.oficina === null ? { ...n, oficina: oficinaDe.get(n.orden) ?? null } : n,
    ),
  };
  return (
    <div className="mt-3">
      <button
        type="button"
        aria-expanded={abierto}
        onClick={() => setAbierto((a) => !a)}
        className="text-sm font-medium text-marca-700 underline"
      >
        {abierto ? 'Ocultar el recorrido dibujado' : 'Ver el recorrido dibujado'}
      </button>
      {abierto && (
        <div className="mt-2">
          <Lienzo
            key={`${flujo.version}-${flujo.paso_actual}-${JSON.stringify(estados)}`}
            codigo={flujo.tipo_codigo}
            version={flujo.version}
            dibujo={dibujo}
            oficinas={oficinas}
            requisitos={[]}
            editable={false}
            estados={estados}
            alto="26rem"
          />
        </div>
      )}
    </div>
  );
}
