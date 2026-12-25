'use client';

import Link from 'next/link';
import { useRef, useState, useTransition } from 'react';

import { Paginas } from '@/components/Paginas';
import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/lib/clases';
import type { ComercioFilaApi, OpcionesPadronApi, PadronApi } from '@/lib/comercio';

import { CAJA, Vacio } from '../../rentas/contribuyentes/Listas';
import { type FiltrosPadron, buscarPadron } from '../acciones';

const SIN_FILTROS: FiltrosPadron = {
  q: '',
  rubro: '',
  localidad: '',
  revisar_domicilio: false,
  investigado: null,
  posibles: false,
  pagina: 1,
};

export function Etiquetas({ c }: { c: ComercioFilaApi }) {
  const etiquetas = [
    c.posible_nuevo && 'A investigar',
    c.revisar_domicilio && 'Domicilio a revisar',
    c.investigado && 'Relevado',
  ].filter(Boolean);
  if (etiquetas.length === 0) return null;
  return (
    <span className="flex flex-wrap gap-1">
      {etiquetas.map((e) => (
        <span key={String(e)} className="rounded-full border border-borde bg-fondo px-2 py-0.5 text-xs">
          {e}
        </span>
      ))}
    </span>
  );
}

/** El texto no va en la dirección de la página: puede ser un nombre o un CUIT. */
export function ListaPadron({
  inicial,
  opciones,
  posibles,
}: {
  inicial: PadronApi;
  opciones: OpcionesPadronApi;
  posibles: boolean;
}) {
  const [datos, setDatos] = useState(inicial);
  const [filtros, setFiltros] = useState<FiltrosPadron>({ ...SIN_FILTROS, posibles });
  const [error, setError] = useState('');
  const [buscando, empezar] = useTransition();
  const [abiertos, setAbiertos] = useState(false);
  const lista = useRef<HTMLDivElement>(null);

  function pedir(nuevos: FiltrosPadron, subir = false) {
    empezar(async () => {
      const r = await buscarPadron(nuevos);
      setError(r.ok ? '' : r.mensaje);
      if (!r.ok) return;
      setDatos(r.datos);
      setFiltros(nuevos);
      if (subir) lista.current?.scrollIntoView({ block: 'start' });
    });
  }

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const mostrar = String(f.get('mostrar') ?? '');
    pedir({
      q: String(f.get('q') ?? '').trim(),
      rubro: String(f.get('rubro') ?? ''),
      localidad: String(f.get('localidad') ?? ''),
      revisar_domicilio: mostrar === 'revisar',
      investigado: mostrar === 'relevados' ? true : mostrar === 'sin-relevar' ? false : null,
      posibles: mostrar === 'posibles' ? true : mostrar === '' ? false : null,
      pagina: 1,
    });
  }

  const t = datos.totales;
  return (
    <div className="space-y-5">
      <form onSubmit={enviar} role="search" className={`${CAJA} grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr_auto]`}>
        <div className="sm:col-span-2 lg:col-span-1">
          <label htmlFor="p-q" className="text-sm font-medium">
            Buscar
          </label>
          <input
            id="p-q"
            name="q"
            maxLength={120}
            autoComplete="off"
            placeholder="Nombre, titular, inscripción, CUIT o domicilio"
            className={CLASE_CAMPO}
          />
        </div>
        <button
          type="button"
          aria-expanded={abiertos}
          aria-controls="p-filtros"
          onClick={() => setAbiertos(!abiertos)}
          className="text-left text-sm text-marca-700 underline sm:hidden"
        >
          {abiertos ? 'Ocultar filtros' : 'Más filtros'}
        </button>
        <div id="p-filtros" className={`${abiertos ? 'grid gap-3' : 'hidden'} sm:contents`}>
          <div>
            <label htmlFor="p-rubro" className="text-sm font-medium">
              Rubro
            </label>
            <select id="p-rubro" name="rubro" className={CLASE_CAMPO}>
              <option value="">Todos</option>
              {opciones.rubros.map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="p-localidad" className="text-sm font-medium">
              Localidad
            </label>
            <select id="p-localidad" name="localidad" className={CLASE_CAMPO}>
              <option value="">Todas</option>
              {opciones.localidades.map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="p-mostrar" className="text-sm font-medium">
              Mostrar
            </label>
            <select id="p-mostrar" name="mostrar" defaultValue={posibles ? 'posibles' : ''} className={CLASE_CAMPO}>
              <option value="">En el padrón municipal ({t.todos - t.posibles})</option>
              <option value="posibles">A investigar ({t.posibles})</option>
              <option value="todos">Todos ({t.todos})</option>
              <option value="relevados">Relevados ({t.investigados})</option>
              <option value="sin-relevar">Sin relevar ({t.todos - t.investigados})</option>
              <option value="revisar">Domicilio a revisar ({t.revisar_domicilio})</option>
            </select>
          </div>
        </div>
        <button type="submit" disabled={buscando} className={CLASE_BOTON_PRINCIPAL}>
          {buscando ? 'Buscando…' : 'Buscar'}
        </button>
      </form>
      <div ref={lista} aria-live="polite" className={`${CAJA} scroll-mt-4 text-sm`}>
        {error ? (
          <p role="alert" className="text-error">
            {error}
          </p>
        ) : datos.comercios.length === 0 ? (
          <Vacio>{t.todos ? 'No hay ninguno que coincida.' : 'El padrón todavía no tiene comercios.'}</Vacio>
        ) : (
          <>
            <p className="mb-3 text-suave">
              {datos.total === 1 ? '1 comercio' : `${datos.total.toLocaleString('es-AR')} comercios`}
            </p>
            <ul className="divide-y divide-borde">
              {datos.comercios.map((c) => (
                <li key={c.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-2 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <Link href={`/comercio/padron/${c.id}`} prefetch={false} className="font-medium text-marca-700 underline">
                      {c.nombre}
                    </Link>
                    <p className="text-suave">
                      {[
                        [c.domicilio, c.localidad].filter(Boolean).join(', ') || 'Sin domicilio',
                        c.titular,
                        c.rubro,
                        c.inscripcion && `Inscripción ${c.inscripcion}`,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                  </div>
                  <Etiquetas c={c} />
                </li>
              ))}
            </ul>
            <Paginas
              pagina={filtros.pagina}
              total={datos.total}
              porPagina={datos.por_pagina}
              ocupado={buscando}
              alCambiar={(pagina) => pedir({ ...filtros, pagina }, true)}
            />
          </>
        )}
      </div>
    </div>
  );
}
