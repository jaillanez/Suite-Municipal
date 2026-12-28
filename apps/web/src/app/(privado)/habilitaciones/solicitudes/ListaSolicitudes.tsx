'use client';

import Link from 'next/link';
import { useState, useTransition } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/lib/clases';
import { fechaHora } from '@/lib/fechas';
import { ETIQUETA_SOLICITUD, claseEstado, type SolicitudFilaApi } from '@/lib/habilitaciones';

import { PorPaginas } from '@/components/PorPaginas';
import { buscarSolicitudes } from '../acciones';

const CERRADAS = new Set(['APROBADA', 'RECHAZADA']);

export function ListaSolicitudes({
  inicial,
  estadoInicial,
  opera,
}: {
  inicial: SolicitudFilaApi[];
  /** Un estado, `ABIERTAS` o vacío (todas). */
  estadoInicial: string;
  opera: boolean;
}) {
  const [busqueda, setBusqueda] = useState<{ filas: SolicitudFilaApi[]; estado: string; filtrada: boolean; version: number } | null>(null);
  const [error, setError] = useState('');
  const [buscando, empezar] = useTransition();
  // Sin una búsqueda, lo que trajo la página: así se ve lo recién cargado.
  const actual = busqueda ?? { filas: inicial, estado: estadoInicial, filtrada: estadoInicial !== '' };
  const filas = actual.estado === 'ABIERTAS' ? actual.filas.filter((s) => !CERRADAS.has(s.estado)) : actual.filas;

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const [q, estado, mias] = [String(f.get('q') ?? '').trim(), String(f.get('estado') ?? ''), f.get('mias') === 'on'];
    empezar(async () => {
      const r = await buscarSolicitudes({ estado: estado === 'ABIERTAS' ? null : estado || null, q, mias });
      setError(r.ok ? '' : r.mensaje);
      if (r.ok) setBusqueda({ filas: r.datos, estado, filtrada: Boolean(q || estado || mias), version: (busqueda?.version ?? 0) + 1 });
    });
  }

  return (
    <>
      <form onSubmit={enviar} className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4" role="search">
        <div className="min-w-48 flex-1">
          <label htmlFor="s-q" className="text-sm font-medium">
            Buscar
          </label>
          <input
            id="s-q"
            name="q"
            maxLength={100}
            autoComplete="off"
            placeholder="Número, razón social, apellido, DNI o calle"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor="s-estado" className="text-sm font-medium">
            Estado
          </label>
          <select id="s-estado" name="estado" defaultValue={estadoInicial} className={CLASE_CAMPO}>
            <option value="">Todos</option>
            <option value="ABIERTAS">Abiertas</option>
            {Object.entries(ETIQUETA_SOLICITUD).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </div>
        {opera && (
          <label className="flex items-center gap-2 pb-2 text-sm">
            <input type="checkbox" name="mias" />
            Las que atiendo yo
          </label>
        )}
        <button type="submit" disabled={buscando} className={CLASE_BOTON_PRINCIPAL}>
          {buscando ? 'Buscando…' : 'Filtrar'}
        </button>
      </form>

      <div aria-live="polite">
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : filas.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          {actual.filtrada ? 'No hay solicitudes que coincidan.' : 'Todavía no llegó ninguna solicitud.'}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-borde bg-white pb-3 [&_nav]:px-3">
          <PorPaginas
            key={String(busqueda?.version ?? 0)}
            className="w-full text-sm"
            encabezado={
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">N.º</th>
                  <th className="px-3 py-2 font-medium">Comercio</th>
                  <th className="hidden px-3 py-2 font-medium sm:table-cell">Titular</th>
                  <th className="px-3 py-2 font-medium">Estado</th>
                  <th className="hidden px-3 py-2 font-medium sm:table-cell">Presentada</th>
                  <th className="hidden px-3 py-2 font-medium sm:table-cell">La atiende</th>
                </tr>
              </thead>
            }
            renglones={filas.map((s) => (
                <tr key={s.id} className="border-t border-borde align-top">
                  <td className="px-3 py-2">
                    <Link href={`/habilitaciones/solicitudes/${s.id}`} className="font-medium text-marca-700 underline">
                      {s.numero}
                    </Link>
                  </td>
                  <td className="px-3 py-2">
                    {s.nombre}
                    <p className="text-xs text-suave">
                      <span className="sm:hidden">
                        {s.titular} · {fechaHora(s.presentada_en)}
                        {s.tomada_por && ` · la atiende ${s.tomada_por}`} ·{' '}
                      </span>
                      {s.domicilio} · {s.rubro}
                      {s.origen === 'MANUAL' && ' · cargada por el área'}
                    </p>
                  </td>
                  <td className="hidden px-3 py-2 sm:table-cell">{s.titular}</td>
                  <td className="px-3 py-2">
                    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${claseEstado(s.estado)}`}>
                      {s.unificada ? 'Unificada' : s.estado_etiqueta}
                    </span>
                    {s.posible_repetida && <span className="mt-1 block text-xs text-amber-900">Posible repetida</span>}
                    {s.correo_por_revisar && <span className="mt-1 block text-xs text-amber-900">Correo por revisar</span>}
                  </td>
                  <td className="hidden px-3 py-2 sm:table-cell">{fechaHora(s.presentada_en)}</td>
                  <td className="hidden px-3 py-2 sm:table-cell">{s.tomada_por || <span className="text-suave">Nadie</span>}</td>
                </tr>
              ))}
          />
        </div>
      )}
      </div>
    </>
  );
}
