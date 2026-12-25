'use client';

import { ArrowDown, ArrowUp } from 'lucide-react';
import Link from 'next/link';
import { useState, useTransition } from 'react';

import { MapaRecorrido, useHayMapa } from '@/components/Mapa';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO } from '@/lib/clases';
import { ETIQUETA_PRECISION, type ParadaApi, mover } from '@/lib/comercio';
import { fechaHora } from '@/lib/fechas';

import { useAviso } from '../../../../presupuesto/Avisos';
import { CAJA } from '../../../../rentas/contribuyentes/Listas';
import { ordenarRuta } from '../../../acciones';

export function Paradas({ ruta, paradas, ordena }: { ruta: string; paradas: ParadaApi[]; ordena: boolean }) {
  const [lista, setLista] = useState(paradas);
  const [error, setError] = useState('');
  const [guardando, guardar] = useTransition();
  const [verMapa, setVerMapa] = useState(false);
  const hayMapa = useHayMapa();
  const avisar = useAviso();
  const cambio = lista.some((p, i) => p.id !== paradas[i]?.id);
  const puntos = lista.flatMap((p, i) =>
    p.lat === null || p.lon === null ? [] : [{ lat: p.lat, lng: p.lon, numero: i + 1, nombre: p.nombre }],
  );

  return (
    <section aria-labelledby="t-paradas" className={CAJA}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="t-paradas" className="text-base font-semibold">
          Paradas
        </h3>
        <div className="flex gap-2 print:hidden">
          {hayMapa && puntos.length > 0 && (
            <button type="button" aria-expanded={verMapa} onClick={() => setVerMapa(!verMapa)} className={CLASE_BOTON_SECUNDARIO}>
              {verMapa ? 'Cerrar el mapa' : 'Ver en el mapa'}
            </button>
          )}
          {cambio && (
            <>
              <button type="button" onClick={() => setLista(paradas)} className={CLASE_BOTON_SECUNDARIO}>
                Deshacer
              </button>
              <button
                type="button"
                disabled={guardando}
                onClick={() =>
                  guardar(async () => {
                    const r = await ordenarRuta(
                      ruta,
                      lista.map((p) => p.id),
                    );
                    setError(r.ok ? '' : r.mensaje);
                    if (r.ok) avisar(r.mensaje);
                  })
                }
                className={CLASE_BOTON_PRINCIPAL}
              >
                {guardando ? 'Guardando…' : 'Guardar el orden'}
              </button>
            </>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-error">
          {error}
        </p>
      )}
      {verMapa && (
        <div className="mt-3">
          <MapaRecorrido puntos={puntos} />
          {puntos.length < lista.length && (
            <p className="mt-1 text-xs text-suave">
              {lista.length - puntos.length === 1 ? 'Falta 1 parada' : `Faltan ${lista.length - puntos.length} paradas`} sin
              ubicación exacta.
            </p>
          )}
        </div>
      )}
      <ol className="mt-3 divide-y divide-borde">
        {lista.map((p, i) => (
          <li key={p.id} className="flex items-start gap-3 py-3">
            <span className="mt-0.5 w-6 shrink-0 text-right font-medium text-suave">{i + 1}</span>
            <div className="min-w-0 flex-1">
              <p className="font-medium">
                {p.habilitacion_id ? (
                  <Link href={`/habilitaciones/${p.habilitacion_id}`} prefetch={false} className="text-marca-700 underline">
                    {p.nombre}
                  </Link>
                ) : p.padron_id ? (
                  <Link href={`/comercio/padron/${p.padron_id}`} prefetch={false} className="text-marca-700 underline">
                    {p.nombre}
                  </Link>
                ) : (
                  p.nombre
                )}
              </p>
              <p className="text-suave">
                {p.domicilio || 'Sin domicilio'}
                {p.precision !== 'coordenada' && ` · ${ETIQUETA_PRECISION[p.precision] ?? ''}`}
              </p>
              {p.motivo && (
                <p className="break-words">
                  {p.es_reclamo && 'Reclamo: '}
                  {p.motivo}
                </p>
              )}
              {p.resultado && (
                <p className="mt-1">
                  <span className={`font-medium ${p.conforme === false ? 'text-error' : ''}`}>
                    {p.resultado_etiqueta}
                    {p.conforme !== null && (p.conforme ? ', conforme' : ', no conforme')}
                  </span>
                  {p.marcada_en && <span className="text-suave"> · {fechaHora(p.marcada_en)}</span>}
                </p>
              )}
              {p.observaciones && <p className="break-words whitespace-pre-line">{p.observaciones}</p>}
              {p.relevamiento_id && (
                <Link href={`/comercio/inspecciones/visitas/${p.relevamiento_id}`} prefetch={false} className="text-marca-700 underline">
                  Ver la visita<span className="sr-only"> a {p.nombre}</span>
                </Link>
              )}
            </div>
            {ordena && (
              <div className="flex shrink-0 gap-1 print:hidden">
                {([-1, 1] as const).map((paso) => (
                  <button
                    key={paso}
                    type="button"
                    disabled={paso === -1 ? i === 0 : i === lista.length - 1}
                    onClick={() => setLista(mover(lista, i, paso))}
                    aria-label={`${paso === -1 ? 'Subir' : 'Bajar'} ${p.nombre}`}
                    className="rounded-md border border-borde p-2 disabled:opacity-30"
                  >
                    {paso === -1 ? <ArrowUp aria-hidden className="size-4" /> : <ArrowDown aria-hidden className="size-4" />}
                  </button>
                ))}
              </div>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
