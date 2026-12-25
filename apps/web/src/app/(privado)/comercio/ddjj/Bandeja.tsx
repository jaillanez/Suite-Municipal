'use client';

import Link from 'next/link';
import { useState, useTransition } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/lib/clases';
import { claseEstadoDdjj, cuitConGuiones, ESTADOS_BANDEJA, type BandejaDdjjApi } from '@/lib/declaraciones';
import { fechaCalendario } from '@/lib/fechas';

import { buscarDeclaraciones } from './acciones';

const ARCA: Record<string, string> = { COINCIDE: 'Coincide', NO_COINCIDE: 'No coincide' };

export function Bandeja({
  anios,
  anio,
  estado,
  inicial,
}: {
  anios: number[];
  anio: number;
  estado: string;
  inicial: BandejaDdjjApi;
}) {
  const [encontrado, setEncontrado] = useState<BandejaDdjjApi | null>(null);
  const [error, setError] = useState('');
  const [buscando, iniciar] = useTransition();
  const b = encontrado ?? inicial;
  const total = Object.values(inicial.cantidades).reduce((a, n) => a + n, 0);
  const enlace = (a: number, e: string) => `/comercio/ddjj?anio=${a}${e ? `&estado=${e}` : ''}`;
  const filtros = [
    { valor: '', etiqueta: 'Todas', cantidad: total },
    ...ESTADOS_BANDEJA.map((e) => ({ ...e, cantidad: inicial.cantidades[e.valor] ?? 0 })),
  ];

  return (
    <>
      <div className="flex flex-wrap gap-2">
        {anios.length > 1 &&
          anios.map((a) => (
            <Link
              key={a}
              href={enlace(a, '')}
              aria-current={a === anio ? 'page' : undefined}
              className={`rounded-md border px-3 py-1 text-sm ${a === anio ? 'border-marca-600 font-medium' : 'border-borde bg-white'}`}
            >
              {a}
            </Link>
          ))}
        {filtros.map((f) => (
          <Link
            key={f.valor}
            href={enlace(anio, f.valor)}
            aria-current={f.valor === estado ? 'page' : undefined}
            className={`rounded-full border px-3 py-1 text-sm ${
              f.valor === estado ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
            }`}
          >
            {f.etiqueta} ({f.cantidad})
          </Link>
        ))}
      </div>
      <form
        role="search"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          const q = String(new FormData(e.currentTarget).get('q') ?? '').trim();
          iniciar(async () => {
            const r = await buscarDeclaraciones(anio, estado, q);
            setError(r.ok ? '' : r.mensaje);
            if (r.ok) setEncontrado(r.datos);
          });
        }}
      >
        <div className="min-w-56 flex-1">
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
        <button type="submit" disabled={buscando} className={CLASE_BOTON_PRINCIPAL}>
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
            {encontrado || estado ? 'No hay declaraciones que coincidan.' : 'Todavía no se presentó ninguna.'}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-borde bg-white">
            <table className="w-full text-sm">
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">N.º</th>
                  <th className="px-3 py-2 font-medium">Comercio</th>
                  <th className="px-3 py-2 font-medium">Presentada</th>
                  <th className="px-3 py-2 font-medium">Estado</th>
                  <th className="px-3 py-2 font-medium">ARCA</th>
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
                    <td className="whitespace-nowrap px-3 py-2">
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
                    <td className="whitespace-nowrap px-3 py-2">
                      {ARCA[d.arca_resultado] ?? <span className="text-suave">Sin verificar</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {b.hay_mas && <p className="mt-2 text-sm text-suave">Hay más: buscá por nombre, CUIT o número.</p>}
      </div>
    </>
  );
}
