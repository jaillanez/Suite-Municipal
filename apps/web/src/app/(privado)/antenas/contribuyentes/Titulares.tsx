'use client';

import Link from 'next/link';
import { useState, useTransition } from 'react';

import { PorPaginas } from '@/components/PorPaginas';
import type { FilaTitularApi } from '@/lib/antenas';
import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/lib/clases';
import { pesos } from '@/lib/presupuesto';

import { buscarTitulares } from '../acciones';
import { Vacio } from '../Partes';

export function Titulares({ inicial, boton }: { inicial: FilaTitularApi[]; boton: React.ReactNode }) {
  const [buscado, setBuscado] = useState<FilaTitularApi[] | null>(null);
  const [error, setError] = useState('');
  const [buscando, iniciar] = useTransition();
  const filas = buscado ?? inicial;
  return (
    <div className="space-y-3">
      <form
        role="search"
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          const q = String(new FormData(e.currentTarget).get('q') ?? '').trim();
          iniciar(async () => {
            const r = await buscarTitulares(q);
            setError(r.ok ? '' : r.mensaje);
            if (r.ok) setBuscado(q ? r.datos : null);
          });
        }}
      >
        <label className="min-w-0 flex-1 basis-56 text-sm font-medium">
          Buscar
          <input name="q" maxLength={100} autoComplete="off" placeholder="Nombre o CUIT" className={`${CLASE_CAMPO} font-normal`} />
        </label>
        <button type="submit" disabled={buscando} className={`${CLASE_BOTON_PRINCIPAL} py-2.5`}>
          {buscando ? 'Buscando…' : 'Buscar'}
        </button>
        {boton}
      </form>
      {error && (
        <p role="alert" className="text-sm text-error">
          {error}
        </p>
      )}
      {filas.length === 0 ? (
        <Vacio>{buscado ? 'No hay contribuyentes que coincidan.' : 'Todavía no hay contribuyentes cargados.'}</Vacio>
      ) : (
        <div className="overflow-x-auto rounded-md border border-borde bg-white">
          <PorPaginas
            className="w-full text-sm"
            encabezado={
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">Contribuyente</th>
                  <th className="px-3 py-2 text-right font-medium">Antenas</th>
                  <th className="px-3 py-2 text-right font-medium">Deuda vencida</th>
                </tr>
              </thead>
            }
            renglones={filas.map((t) => (
              <tr key={t.id} className="border-t border-borde align-top">
                <td className="px-3 py-2">
                  <Link href={`/antenas/contribuyentes/${t.id}`} className="font-medium text-marca-700 underline">
                    {t.nombre}
                  </Link>
                  <p className="text-xs text-suave">CUIT {t.cuit}</p>
                </td>
                <td className="px-3 py-2 text-right tabular-nums">{t.antenas}</td>
                <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                  {Number(t.vencida) > 0 ? pesos(t.vencida) : <span className="text-suave">No</span>}
                </td>
              </tr>
            ))}
          />
        </div>
      )}
    </div>
  );
}
