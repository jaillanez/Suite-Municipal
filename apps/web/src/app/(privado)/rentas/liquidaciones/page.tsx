import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import { CLASE_ESTADO, ETIQUETA_ESTADO, ETIQUETA_OBJETO, type EstadoLiquidacion, type ListaLiquidacionesApi } from '@/lib/rentas';

import { accesoRentas, leer } from '../datos';

export const metadata: Metadata = { title: 'Liquidaciones · Rentas' };

const RUTA = '/rentas/liquidaciones';

export default async function Liquidaciones({
  searchParams,
}: {
  searchParams: Promise<{ estado?: string; q?: string; pagina?: string }>;
}) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { estado = '', q = '', pagina = '' } = await searchParams;
  const valido = Object.hasOwn(ETIQUETA_ESTADO, estado) ? (estado as EstadoLiquidacion) : '';
  const buscar = q.slice(0, 100);
  const numero = /^[1-9]\d{0,3}$/.test(pagina) ? Number(pagina) : 1;
  const parametros = (p: number) => {
    const x = new URLSearchParams();
    if (valido) x.set('estado', valido);
    if (buscar) x.set('q', buscar);
    if (p > 1) x.set('pagina', String(p));
    return x.toString();
  };
  const api = new URLSearchParams({ texto: buscar, pagina: String(numero) });
  if (valido) api.set('estado', valido);
  const lista = await leer<ListaLiquidacionesApi>(
    `/api/v1/rentas/liquidaciones?${api.toString()}`,
    'No pudimos cargar las liquidaciones.',
  );
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-sm text-suave">
          Lo que tiene que pagar una persona por un trámite o un arancel. Se paga en la caja de Tesorería con el número de
          la liquidación.
        </p>
        {acceso.datos.rubros.length > 0 && (
          <Link href={`${RUTA}/nueva`} className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
            Nueva liquidación
          </Link>
        )}
      </div>
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4" role="search">
        <div className="min-w-48 flex-1">
          <label htmlFor="l-q" className="text-sm font-medium">
            Buscar
          </label>
          <input
            id="l-q"
            name="q"
            defaultValue={buscar}
            maxLength={100}
            placeholder="Número, nombre, DNI o CUIT, nomenclatura o comercio"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor="l-estado" className="text-sm font-medium">
            Estado
          </label>
          <select id="l-estado" name="estado" defaultValue={valido} className={CLASE_CAMPO}>
            <option value="">Todos</option>
            {Object.entries(ETIQUETA_ESTADO).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="rounded-md border border-borde bg-white px-4 py-2 text-sm">
          Filtrar
        </button>
      </form>
      {!lista.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {lista.mensaje}
        </p>
      ) : lista.datos.filas.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          {valido || buscar ? 'No hay liquidaciones que coincidan.' : 'Todavía no hay liquidaciones.'}
        </p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            <table className="w-full text-sm">
              <caption className="sr-only">Liquidaciones de aranceles</caption>
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">Liquidación</th>
                  <th className="px-3 py-2 font-medium">A nombre de</th>
                  <th className="px-3 py-2 font-medium">Vence</th>
                  <th className="px-3 py-2 font-medium">Estado</th>
                  <th className="px-3 py-2 text-right font-medium">Importe</th>
                </tr>
              </thead>
              <tbody>
                {lista.datos.filas.map((l) => (
                  <tr key={l.id} className="border-t border-borde align-top">
                    <td className="px-3 py-2 whitespace-nowrap">
                      <Link href={`${RUTA}/${l.id}`} className="font-medium text-marca-700 underline">
                        {l.numero}
                      </Link>
                      <p className="text-xs text-suave">{fechaCalendario(l.fecha)}</p>
                    </td>
                    <td className="px-3 py-2">
                      {l.contribuyente}
                      <p className="text-xs text-suave">
                        {l.documento}
                        {l.referencia && ` · ${l.referencia}`}
                      </p>
                      {l.objeto !== 'ninguno' && (
                        <p className="text-xs text-suave">
                          {ETIQUETA_OBJETO[l.objeto]} {l.objeto_numero}
                        </p>
                      )}
                    </td>
                    <td className="px-3 py-2">{fechaCalendario(l.vence_el)}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${CLASE_ESTADO[l.estado]}`}>
                        {ETIQUETA_ESTADO[l.estado]}
                      </span>
                      {l.recibo && <p className="text-xs text-suave">Recibo {l.recibo}</p>}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{pesos(l.importe)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {lista.datos.total > lista.datos.por_pagina && (
            <nav aria-label="Páginas" className="flex items-center justify-between text-sm">
              {numero > 1 ? (
                <Link href={`${RUTA}?${parametros(numero - 1)}`} className="text-marca-700 underline">
                  Más nuevas
                </Link>
              ) : (
                <span />
              )}
              <span className="text-suave">{lista.datos.total} liquidaciones</span>
              {numero * lista.datos.por_pagina < lista.datos.total ? (
                <Link href={`${RUTA}?${parametros(numero + 1)}`} className="text-marca-700 underline">
                  Más antiguas
                </Link>
              ) : (
                <span />
              )}
            </nav>
          )}
        </>
      )}
    </div>
  );
}
