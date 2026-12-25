'use client';

import { useState, useTransition } from 'react';

import { CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/lib/clases';
import type { ComercioFilaApi } from '@/lib/comercio';

import { buscarPadron, vincularComercio } from '../../../comercio/acciones';
import { Accion } from '../../../presupuesto/Accion';

/** Une la solicitud con su comercio del padrón. Lo elige una persona: un nombre parecido no alcanza. */
export function UnirComercio({ solicitud, unido, sugerencia }: { solicitud: string; unido: string; sugerencia: string }) {
  return (
    <Accion
      accion={vincularComercio}
      ocultos={{ solicitud }}
      texto={unido ? 'Cambiar' : 'Unir'}
      titulo="Unir con un comercio del padrón"
      accesible="el comercio del padrón"
      textoConfirmar="Guardar"
      ancho="40rem"
    >
      <Elegir unido={unido} sugerencia={sugerencia} />
    </Accion>
  );
}

function Elegir({ unido, sugerencia }: { unido: string; sugerencia: string }) {
  const [q, setQ] = useState(sugerencia);
  const [filas, setFilas] = useState<ComercioFilaApi[] | null>(null);
  const [error, setError] = useState('');
  const [buscando, empezar] = useTransition();

  function buscar() {
    empezar(async () => {
      const r = await buscarPadron({ q: q.trim() });
      setError(r.ok ? '' : r.mensaje);
      setFilas(r.ok ? r.datos.comercios : null);
    });
  }

  return (
    <>
      <label htmlFor="u-q" className="mt-4 block text-sm font-medium">
        Nombre, inscripción, CUIT o domicilio
      </label>
      <div className="flex items-end gap-2">
        <input
          id="u-q"
          value={q}
          maxLength={120}
          autoComplete="off"
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            // Enter busca: todavía no hay nada elegido para guardar.
            if (e.key === 'Enter') {
              e.preventDefault();
              buscar();
            }
          }}
          className={CLASE_CAMPO}
        />
        <button type="button" onClick={buscar} disabled={buscando} className={CLASE_BOTON_SECUNDARIO}>
          {buscando ? 'Buscando…' : 'Buscar'}
        </button>
      </div>
      <div aria-live="polite" className="mt-3 text-sm">
        {error && <p className="text-error">{error}</p>}
        {filas?.length === 0 && <p className="text-suave">No hay ninguno que coincida.</p>}
        <div className="max-h-72 divide-y divide-borde overflow-y-auto">
          {filas?.map((c) => (
            <label key={c.id} className="flex items-start gap-3 py-2">
              <input type="radio" name="comercio" value={c.id} required defaultChecked={c.id === unido} className="mt-1" />
              <span>
                <span className="block font-medium">{c.nombre}</span>
                <span className="block text-suave">
                  {[c.domicilio, c.titular, c.inscripcion && `Inscripción ${c.inscripcion}`].filter(Boolean).join(' · ')}
                </span>
              </span>
            </label>
          ))}
          {unido && (
            <label className="flex items-start gap-3 py-2">
              <input type="radio" name="comercio" value="" required className="mt-1" /> Dejar sin unir
            </label>
          )}
        </div>
      </div>
    </>
  );
}
