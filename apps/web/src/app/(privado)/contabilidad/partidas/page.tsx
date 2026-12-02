import { Search } from 'lucide-react';
import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { ObjetoGastoApi, PartidaApi, SectorApi } from '@/lib/contabilidad';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

import { FormularioPartida } from './FormularioPartida';

export const metadata: Metadata = { title: 'Partidas presupuestarias' };

type Parametros = Record<string, string | string[] | undefined>;

function valor(p: Parametros, clave: string, largo: number): string {
  const v = p[clave];
  return typeof v === 'string' ? v.slice(0, largo) : '';
}

export default async function Partidas({ searchParams }: { searchParams: Promise<Parametros> }) {
  const [resultado, parametros] = await Promise.all([sesionActual(), searchParams]);
  if (resultado.tipo !== 'ok') return null;
  const puedeEditar = resultado.sesion.permisos.includes('administrar_contabilidad');

  const q = valor(parametros, 'q', 100);
  const tipo = valor(parametros, 'tipo', 10);
  const objeto = valor(parametros, 'objeto', 5);
  const sector = valor(parametros, 'sector', 20);
  const inactivas = parametros.inactivas === 'si';

  let partidas: PartidaApi[] = [];
  let objetos: ObjetoGastoApi[] = [];
  let sectores: SectorApi[] = [];
  let error: string | null = null;
  try {
    const qs = new URLSearchParams({ q, tipo, objeto, sector, solo_activas: inactivas ? 'false' : 'true' });
    [partidas, objetos, sectores] = await Promise.all([
      llamarApi<PartidaApi[]>(`/api/v1/contabilidad/partidas?${qs.toString()}`),
      llamarApi<ObjetoGastoApi[]>('/api/v1/contabilidad/objetos-gasto'),
      llamarApi<SectorApi[]>('/api/v1/contabilidad/sectores'),
    ]);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las partidas.';
  }

  const nombreObjeto = new Map(objetos.map((o) => [o.prefijo, o.nombre]));
  const nombreSector = new Map(sectores.map((s) => [s.codigo, s.nombre]));
  const hayFiltro = Boolean(q || tipo || objeto || sector);

  return (
    <section aria-labelledby="t-partidas">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-partidas" className="text-lg font-semibold">
            Partidas presupuestarias
          </h2>
          <p className="text-sm text-suave">
            Las partidas de gastos se cargaron del presupuesto y la ejecución oficiales 2025/2026. Las directas son
            de un solo sector; las compartidas las usan varios.
          </p>
        </div>
        {puedeEditar && !error && <FormularioPartida sectores={sectores} />}
      </div>

      <form role="search" className="mt-4 grid gap-3 rounded-lg border border-borde bg-white p-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="sm:col-span-2 lg:col-span-4">
          <label htmlFor="f-q" className="block text-sm font-medium">
            Buscar por código o descripción
          </label>
          <input
            id="f-q"
            name="q"
            defaultValue={q}
            maxLength={100}
            placeholder="Ej.: 2-01-02 o útiles de oficina"
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />
        </div>
        <div>
          <label htmlFor="f-tipo" className="block text-sm font-medium">
            Tipo
          </label>
          <select id="f-tipo" name="tipo" defaultValue={tipo} className="mt-1 w-full rounded-md border border-borde bg-white px-3 py-2">
            <option value="">Todas</option>
            <option value="gasto">Gastos</option>
            <option value="recurso">Recursos</option>
          </select>
        </div>
        <div>
          <label htmlFor="f-objeto" className="block text-sm font-medium">
            Objeto del gasto
          </label>
          <select id="f-objeto" name="objeto" defaultValue={objeto} className="mt-1 w-full rounded-md border border-borde bg-white px-3 py-2">
            <option value="">Todos</option>
            {objetos.map((o) => (
              <option key={o.prefijo} value={o.prefijo}>
                {o.prefijo_formateado} {o.nombre}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="f-sector" className="block text-sm font-medium">
            Sector
          </label>
          <select id="f-sector" name="sector" defaultValue={sector} className="mt-1 w-full rounded-md border border-borde bg-white px-3 py-2">
            <option value="">Todos</option>
            <option value="compartida">Solo compartidas</option>
            <option value="pendiente">Directas sin sector</option>
            {sectores.map((s) => (
              <option key={s.codigo} value={s.codigo}>
                {s.nombre}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col justify-end gap-2">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="inactivas" value="si" defaultChecked={inactivas} />
            Incluir dadas de baja
          </label>
          <button type="submit" className="inline-flex items-center justify-center gap-1 rounded-md border border-borde bg-white px-3 py-2 text-sm hover:bg-fondo">
            <Search aria-hidden className="size-4" />
            Buscar
          </button>
        </div>
      </form>

      {error ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : partidas.length === 0 ? (
        <p className="mt-5 rounded-md border border-borde bg-white p-4 text-suave">
          {hayFiltro ? 'No hay partidas con este filtro.' : 'Todavía no hay partidas cargadas.'}
        </p>
      ) : (
        <>
          <p className="mt-5 text-sm text-suave" aria-live="polite">
            {partidas.length} {partidas.length === 1 ? 'partida' : 'partidas'}
          </p>
          <ul className="mt-2 divide-y divide-borde rounded-lg border border-borde bg-white">
            {partidas.map((p) => (
              <li key={p.codigo} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                  <p className={`font-medium ${p.activo ? '' : 'text-suave line-through'}`}>
                    <span className="mr-2 font-mono text-sm">{p.codigo_formateado}</span>
                    {p.descripcion}
                  </p>
                  <p className="mt-1 flex flex-wrap gap-2 text-xs">
                    <span className="rounded bg-fondo px-2 py-0.5">{p.tipo_etiqueta}</span>
                    {p.objeto_prefijo && (
                      <span className="rounded bg-fondo px-2 py-0.5">
                        {nombreObjeto.get(p.objeto_prefijo) ?? p.objeto_prefijo}
                      </span>
                    )}
                    {p.asignacion === 'compartida' && <span className="rounded bg-fondo px-2 py-0.5">Compartida</span>}
                    {p.asignacion === 'directa' && p.sector_codigo && (
                      <span className="rounded bg-fondo px-2 py-0.5">
                        Directa · {nombreSector.get(p.sector_codigo) ?? p.sector_codigo}
                      </span>
                    )}
                    {p.sector_pendiente && (
                      <span className="rounded bg-marca-50 px-2 py-0.5 text-marca-700">Directa · falta el sector</span>
                    )}
                    {!p.activo && <span className="rounded bg-fondo px-2 py-0.5">Dada de baja</span>}
                  </p>
                  <p className="mt-1 text-xs text-suave">
                    {p.origen} · Última modificación: {fechaHora(p.actualizado_en)} por {p.actualizado_por}
                  </p>
                </div>
                {puedeEditar && (
                  <div className="shrink-0">
                    <FormularioPartida partida={p} sectores={sectores} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
