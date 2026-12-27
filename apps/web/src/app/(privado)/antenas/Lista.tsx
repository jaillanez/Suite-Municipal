'use client';

import { Map as IconoMapa } from 'lucide-react';
import Link from 'next/link';
import { useState, useTransition } from 'react';

import { MapaRecorrido, useHayMapa } from '@/components/Mapa';
import { Modal } from '@/components/Modal';
import { Paginas } from '@/components/Paginas';
import { descripcion, type ListaAntenasApi, marcaAntena, VER, type VerAntenas } from '@/lib/antenas';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/lib/clases';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { buscarAntenas } from './acciones';
import { Estado } from './Partes';

interface Filtros {
  q: string;
  ver: VerAntenas;
  pagina: number;
}

export function Lista({
  filtros: iniciales,
  inicial,
  cantidades,
  botones,
}: {
  filtros: Filtros;
  inicial: ListaAntenasApi;
  cantidades: Record<VerAntenas, number>;
  botones: React.ReactNode;
}) {
  const [filtros, setFiltros] = useState(iniciales);
  // Lo buscado se guarda; sin buscar se muestra lo del servidor, que se renueva al guardar algo.
  const [buscado, setBuscado] = useState<ListaAntenasApi | null>(null);
  const [error, setError] = useState('');
  const [buscando, iniciar] = useTransition();
  const [mapa, setMapa] = useState(false);
  const hayMapa = useHayMapa();
  const lista = buscado ?? inicial;

  function pedir(cambios: Partial<Filtros>) {
    const nuevos = { ...filtros, pagina: 1, ...cambios };
    const direccion = new URLSearchParams();
    if (nuevos.ver !== 'activas') direccion.set('ver', nuevos.ver);
    if (nuevos.pagina > 1 && !nuevos.q) direccion.set('pagina', String(nuevos.pagina));
    window.history.replaceState(null, '', `/antenas${direccion.size ? `?${direccion}` : ''}`);
    setFiltros(nuevos);
    iniciar(async () => {
      const r = await buscarAntenas(nuevos);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok) setBuscado(r.datos);
    });
  }

  return (
    <section aria-label="Lista de antenas" className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <form
          role="search"
          className="flex min-w-0 flex-1 basis-80 items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            pedir({ q: String(new FormData(e.currentTarget).get('q') ?? '').trim() });
          }}
        >
          <label className="min-w-0 flex-1 text-sm font-medium">
            <span className="max-sm:sr-only">Buscar</span>
            <input
              name="q"
              maxLength={100}
              autoComplete="off"
              placeholder="Contribuyente, domicilio o código"
              className={`${CLASE_CAMPO} font-normal`}
            />
          </label>
          <button type="submit" disabled={buscando} className={`${CLASE_BOTON_PRINCIPAL} py-2.5`}>
            {buscando ? 'Buscando…' : 'Buscar'}
          </button>
        </form>
        <label className="text-sm font-medium max-sm:w-full">
          <span className="max-sm:sr-only">Ver</span>
          <select
            value={filtros.ver}
            onChange={(e) => pedir({ ver: e.target.value as VerAntenas })}
            className={`${CLASE_CAMPO} font-normal`}
          >
            {VER.map((v) => (
              <option key={v.valor} value={v.valor}>
                {v.etiqueta} ({cantidades[v.valor] ?? 0})
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        {botones}
        {hayMapa && lista.puntos.length > 0 && (
          <button
            type="button"
            onClick={() => setMapa(true)}
            className={`${CLASE_BOTON_SECUNDARIO} inline-flex items-center gap-2 bg-white`}
          >
            <IconoMapa aria-hidden className="size-4" />
            <span>
              Ver<span className="max-sm:sr-only"> en el</span> mapa
            </span>
          </button>
        )}
      </div>
      <div aria-live="polite">
        {error ? (
          <p role="alert" className="text-sm text-error">
            {error}
          </p>
        ) : lista.filas.length === 0 ? (
          <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
            {filtros.q || filtros.ver !== 'activas' ? 'No hay antenas que coincidan.' : 'Todavía no hay antenas cargadas.'}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-borde bg-white">
            <table className="w-full text-sm">
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">Antena</th>
                  <th className="px-3 py-2 font-medium max-sm:hidden">Contribuyente</th>
                  <th className="px-3 py-2 font-medium max-md:hidden">Inspección</th>
                  <th className="px-3 py-2 text-right font-medium max-sm:hidden">Deuda vencida</th>
                  <th className="px-3 py-2 font-medium">Estado</th>
                </tr>
              </thead>
              <tbody>
                {lista.filas.map(({ antena: a, ...f }) => (
                  <tr key={a.id} className="border-t border-borde align-top">
                    <td className="px-3 py-2">
                      <Link href={`/antenas/${a.id}`} className="font-medium text-marca-700 underline">
                        N.º {a.numero}
                        {a.codigo_empresa && ` · ${a.codigo_empresa}`}
                      </Link>
                      <p className="text-xs text-suave">{a.domicilio}</p>
                      <p className="text-xs text-suave sm:hidden">{f.titular}</p>
                    </td>
                    <td className="px-3 py-2 max-sm:hidden">
                      {f.titular}
                      <p className="text-xs text-suave">{descripcion(a)}</p>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 max-md:hidden">
                      {f.ultima_inspeccion ? fechaCalendario(f.ultima_inspeccion) : <span className="text-suave">Sin inspección</span>}
                      {f.conforme === false && <p className="text-xs text-error">Con observaciones</p>}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums max-sm:hidden">
                      {Number(f.vencida) > 0 ? pesos(f.vencida) : <span className="text-suave">No</span>}
                    </td>
                    <td className="px-3 py-2">
                      <Estado marca={marcaAntena(a)} />
                      {f.falta.length > 0 && (
                        <p className="mt-1 text-xs text-amber-900">
                          {f.falta.length === 1 ? 'Falta 1 dato' : `Faltan ${f.falta.length} datos`}
                        </p>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Paginas
          pagina={filtros.pagina}
          total={lista.total}
          porPagina={lista.por_pagina}
          alCambiar={(pagina) => pedir({ pagina })}
          ocupado={buscando}
        />
      </div>
      <Modal abierto={mapa} alCerrar={() => setMapa(false)} idTitulo="mapa-antenas" titulo="Antenas en el mapa" ancho="60rem">
        <div className="mt-3">
          <MapaRecorrido
            titulo="Mapa con las antenas"
            puntos={lista.puntos.map((p) => ({
              numero: p.numero,
              lat: p.lat,
              lng: p.lng,
              nombre: `${p.titular}${p.codigo ? ` · ${p.codigo}` : ''} · ${p.domicilio}`,
            }))}
          />
        </div>
        <div className="mt-4 flex justify-end">
          <button type="button" onClick={() => setMapa(false)} className={CLASE_BOTON_PRINCIPAL}>
            Cerrar
          </button>
        </div>
      </Modal>
    </section>
  );
}
