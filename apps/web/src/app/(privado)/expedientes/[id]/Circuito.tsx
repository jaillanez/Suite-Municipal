import { Check } from 'lucide-react';

import type { EtapaApi } from '@/lib/asistente';

/** Barra con las etapas del expediente de compra: hechas con tilde, la actual resaltada. */
export function BarraCircuito({ etapas }: { etapas: EtapaApi[] }) {
  if (etapas.length === 0) return null;
  const hechas = etapas.filter((e) => e.estado === 'hecha').length;
  return (
    <section aria-labelledby="t-circuito" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 id="t-circuito" className="font-semibold">
          Circuito de la compra
        </h2>
        <p className="text-sm text-suave">
          {hechas} de {etapas.length} etapas
        </p>
      </div>
      <ol className="mt-3 flex gap-1 overflow-x-auto pb-1">
        {etapas.map((e, i) => (
          <li key={e.clave} className="flex min-w-[5.5rem] flex-1 flex-col items-center text-center">
            <div className="flex w-full items-center">
              <span className={`h-0.5 flex-1 ${i === 0 ? 'invisible' : e.estado === 'pendiente' ? 'bg-borde' : 'bg-marca-600'}`} />
              <span
                aria-hidden
                className={`flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                  e.estado === 'hecha'
                    ? 'bg-marca-600 text-white'
                    : e.estado === 'actual'
                      ? 'bg-white text-marca-700 ring-2 ring-marca-600'
                      : 'bg-fondo text-suave ring-1 ring-borde'
                }`}
              >
                {e.estado === 'hecha' ? <Check className="size-4" /> : i + 1}
              </span>
              <span
                className={`h-0.5 flex-1 ${i === etapas.length - 1 ? 'invisible' : e.estado === 'hecha' ? 'bg-marca-600' : 'bg-borde'}`}
              />
            </div>
            <span
              className={`mt-1 text-xs ${e.estado === 'actual' ? 'font-semibold text-marca-700' : e.estado === 'hecha' ? '' : 'text-suave'}`}
            >
              {e.nombre}
              <span className="sr-only">
                {e.estado === 'hecha' ? ' (hecha)' : e.estado === 'actual' ? ' (etapa actual)' : ' (pendiente)'}
              </span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
