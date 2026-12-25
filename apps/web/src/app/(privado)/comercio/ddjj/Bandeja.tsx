'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { Paginas } from '@/components/Paginas';
import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/lib/clases';
import {
  claseEstadoDdjj,
  cuitConGuiones,
  ESTADOS_BANDEJA,
  type BandejaDdjjApi,
  type FiltrosDdjj,
} from '@/lib/declaraciones';
import { fechaCalendario } from '@/lib/fechas';

import { buscarDeclaraciones } from './acciones';

const ARCA: Record<string, string> = { COINCIDE: 'Coincide', NO_COINCIDE: 'No coincide' };

/** El año, el estado y la página van en la dirección. Lo buscado no: puede ser un CUIT. */
export function Bandeja({
  anios,
  filtros: iniciales,
  inicial,
}: {
  anios: number[];
  filtros: FiltrosDdjj;
  inicial: BandejaDdjjApi;
}) {
  const [filtros, setFiltros] = useState(iniciales);
  const [b, setBandeja] = useState(inicial);
  const [error, setError] = useState('');
  const [buscando, iniciar] = useTransition();
  const router = useRouter();
  const todas = Object.values(b.cantidades).reduce((a, n) => a + n, 0);

  function pedir(cambios: Partial<FiltrosDdjj>) {
    const nuevos = { ...filtros, pagina: 1, ...cambios };
    const direccion = new URLSearchParams({ anio: String(nuevos.anio) });
    if (nuevos.estado) direccion.set('estado', nuevos.estado);
    if (nuevos.pagina > 1 && !nuevos.q) direccion.set('pagina', String(nuevos.pagina));
    if (nuevos.anio !== filtros.anio) {
      router.replace(`/comercio/ddjj?${direccion}`); // cambia también el encabezado
      return;
    }
    window.history.replaceState(null, '', `/comercio/ddjj?${direccion}`);
    setFiltros(nuevos);
    iniciar(async () => {
      const r = await buscarDeclaraciones(nuevos);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok) setBandeja(r.datos);
    });
  }

  return (
    <>
      <form
        role="search"
        className="grid grid-cols-2 items-end gap-3 sm:flex"
        onSubmit={(e) => {
          e.preventDefault();
          pedir({ q: String(new FormData(e.currentTarget).get('q') ?? '').trim() });
        }}
      >
        <div className="col-span-2 min-w-0 sm:flex-1">
          <label htmlFor="d-q" className="text-sm font-medium">
            Buscar
          </label>
          <input
            id="d-q"
            name="q"
            maxLength={100}
            autoComplete="off"
            placeholder="Comercio, titular, CUIT o número"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor="d-estado" className="text-sm font-medium">
            Estado
          </label>
          <select
            id="d-estado"
            value={filtros.estado}
            onChange={(e) => pedir({ estado: e.target.value })}
            className={CLASE_CAMPO}
          >
            <option value="">Todas ({todas})</option>
            {ESTADOS_BANDEJA.map((e) => (
              <option key={e.valor} value={e.valor}>
                {e.etiqueta} ({b.cantidades[e.valor] ?? 0})
              </option>
            ))}
          </select>
        </div>
        {anios.length > 1 && (
          <div>
            <label htmlFor="d-anio" className="text-sm font-medium">
              Año
            </label>
            <select
              id="d-anio"
              value={filtros.anio}
              onChange={(e) => pedir({ anio: Number(e.target.value) })}
              className={CLASE_CAMPO}
            >
              {anios.map((a) => (
                <option key={a}>{a}</option>
              ))}
            </select>
          </div>
        )}
        <button type="submit" disabled={buscando} className={`${CLASE_BOTON_PRINCIPAL} py-2.5`}>
          {buscando ? 'Buscando…' : 'Buscar'}
        </button>
      </form>
      <div aria-live="polite">
        {error ? (
          <p role="alert" className="text-sm text-error">
            {error}
          </p>
        ) : b.filas.length === 0 ? (
          <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
            {filtros.q || filtros.estado ? 'No hay declaraciones que coincidan.' : 'Todavía no se presentó ninguna.'}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-borde bg-white">
            <table className="w-full text-sm">
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">N.º</th>
                  <th className="px-3 py-2 font-medium">Comercio</th>
                  <th className="px-3 py-2 font-medium max-sm:hidden">Presentada</th>
                  <th className="px-3 py-2 font-medium">Estado</th>
                  <th className="px-3 py-2 font-medium max-sm:hidden">ARCA</th>
                </tr>
              </thead>
              <tbody>
                {b.filas.map((d) => (
                  <tr key={d.id} className="border-t border-borde align-top">
                    <td className="px-3 py-2">
                      <Link href={`/comercio/ddjj/${d.id}`} className="font-medium text-marca-700 underline">
                        {d.numero}
                      </Link>
                    </td>
                    <td className="px-3 py-2">
                      {d.comercio}
                      <p className="text-xs text-suave">
                        {d.nombre} · {cuitConGuiones(d.cuit)}
                      </p>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 max-sm:hidden">
                      {fechaCalendario(d.presentada_el)}
                      {d.fuera_de_termino && <p className="text-xs text-error">Fuera de término</p>}
                      {d.origen === 'PAPEL' && <p className="text-xs text-suave">En papel</p>}
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={`inline-block whitespace-nowrap rounded-full border px-2 py-0.5 text-xs ${claseEstadoDdjj(d.estado)}`}
                      >
                        {d.estado_etiqueta}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 max-sm:hidden">
                      {ARCA[d.arca_resultado] ?? <span className="text-suave">Sin verificar</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Paginas
          pagina={filtros.pagina}
          total={b.total}
          porPagina={b.por_pagina}
          alCambiar={(pagina) => pedir({ pagina })}
          ocupado={buscando}
        />
      </div>
    </>
  );
}
