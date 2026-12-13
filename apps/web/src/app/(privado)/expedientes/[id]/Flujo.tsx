import { Check, CircleAlert, CircleCheck } from 'lucide-react';

import type { FlujoExpedienteApi, OficinaApi } from '@/lib/expedientes';

import { PlazoEtiqueta } from '../Lista';
import { VerDibujo } from './VerDibujo';

/** Recorrido de oficinas según el flujo del tipo de trámite: hechos con tilde, el actual
 * resaltado. Debajo, lo que pide el paso actual para dar el pase. */
export function BarraFlujo({
  flujo,
  nombre,
  oficinas = [],
}: {
  flujo: FlujoExpedienteApi;
  nombre: (codigo: string) => string;
  oficinas?: OficinaApi[];
}) {
  const hechos = flujo.pasos.filter((p) => p.estado === 'hecho').length;
  return (
    <section aria-labelledby="t-flujo" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="t-flujo" className="font-semibold">
          Recorrido del trámite: {flujo.tipo_nombre}
        </h2>
        <p className="text-sm text-suave">
          {hechos} de {flujo.pasos.length} pasos
        </p>
      </div>
      {flujo.plazo && (
        <p className="mt-2">
          <PlazoEtiqueta plazo={flujo.plazo} />
          <span className="ml-2 text-xs text-suave">
            Plazo del paso: {flujo.plazo.dias} {flujo.plazo.dias === 1 ? 'día hábil' : 'días hábiles'} desde que llegó
            a la oficina.
          </span>
        </p>
      )}
      <ol className="mt-3 flex gap-1 overflow-x-auto pb-1">
        {flujo.pasos.map((p, i) => (
          <li key={p.orden} className="flex min-w-[6.5rem] flex-1 flex-col items-center text-center">
            <div className="flex w-full items-center">
              <span
                className={`h-0.5 flex-1 ${i === 0 ? 'invisible' : p.estado === 'pendiente' ? 'bg-borde' : 'bg-marca-600'}`}
              />
              <span
                aria-hidden
                className={`flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                  p.estado === 'hecho'
                    ? 'bg-marca-600 text-white'
                    : p.estado === 'actual'
                      ? 'bg-white text-marca-700 ring-2 ring-marca-600'
                      : 'bg-fondo text-suave ring-1 ring-borde'
                }`}
              >
                {p.estado === 'hecho' ? <Check className="size-4" /> : p.orden}
              </span>
              <span
                className={`h-0.5 flex-1 ${i === flujo.pasos.length - 1 ? 'invisible' : p.estado === 'hecho' ? 'bg-marca-600' : 'bg-borde'}`}
              />
            </div>
            <span
              className={`mt-1 text-xs ${p.estado === 'actual' ? 'font-semibold text-marca-700' : p.estado === 'hecho' ? '' : 'text-suave'}`}
            >
              {nombre(p.oficina)}
              <span className="block font-normal text-suave">{p.tarea}</span>
              <span className="sr-only">
                {p.estado === 'hecho' ? ' (hecho)' : p.estado === 'actual' ? ' (paso actual)' : ' (pendiente)'}
              </span>
            </span>
          </li>
        ))}
      </ol>
      <VerDibujo flujo={flujo} oficinas={oficinas} />
    </section>
  );
}

/** Lo que pide el flujo para dar el pase, con tilde o con alerta. */
export function RequisitosDelPase({
  flujo,
  nombre,
}: {
  flujo: FlujoExpedienteApi;
  nombre: (codigo: string) => string;
}) {
  if (flujo.requisitos.length === 0) return null;
  return (
    <div className="mt-3">
      <p className="text-sm font-medium">
        {flujo.caminos && flujo.caminos.length > 0
          ? 'Para dar el pase (depende de la respuesta de la decisión):'
          : flujo.siguiente
            ? `Para pasar a ${nombre(flujo.siguiente)}:`
            : 'Para terminar el trámite:'}
      </p>
      <ul className="mt-1 space-y-1 text-sm" aria-label="Requisitos del pase">
        {flujo.requisitos.map((r) => (
          <li key={r.clave + r.texto} className="flex items-start gap-2">
            {r.cumplido ? (
              <CircleCheck aria-label="Cumplido" className="mt-0.5 size-4 shrink-0 text-exito" />
            ) : (
              <CircleAlert aria-label="Falta" className="mt-0.5 size-4 shrink-0 text-amber-700" />
            )}
            <span className={r.cumplido ? 'text-suave' : ''}>{r.texto}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
