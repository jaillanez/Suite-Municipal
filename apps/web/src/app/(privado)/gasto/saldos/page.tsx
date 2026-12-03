import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { SaldoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { parametro, type Parametros } from '../../expedientes/datos';
import { EditarAfectado } from '../Ajustes';
import { accesoGasto } from '../datos';

export const metadata: Metadata = { title: 'Saldos por partida' };

export default async function Saldos({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoGasto();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  const p = await searchParams;
  const q = parametro(p, 'q', 60).toLowerCase();
  const anio = acceso.anio;
  let filas: SaldoApi[] = [];
  let error: string | null = null;
  try {
    filas = await llamarApi<SaldoApi[]>(`/api/v1/gasto/saldos?anio=${anio}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los saldos.';
  }
  const edita = acceso.es_contaduria || acceso.configura;
  const visibles = q
    ? filas.filter((f) => `${f.partida} ${f.partida_formateada} ${f.descripcion}`.toLowerCase().includes(q))
    : filas;
  return (
    <div className="space-y-4">
      <p className="text-sm text-suave">
        Saldo = crédito vigente {anio} − lo afectado antes de usar el sistema − las preventivas emitidas acá. El crédito
        vigente es el oficial cargado desde suite-tarjeta.{' '}
        {edita
          ? 'Contaduría carga una vez por partida lo que ya afectó en su sistema anterior (botón «Editar»).'
          : 'Lo afectado antes del sistema lo carga Contaduría.'}
      </p>
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4">
        <div className="min-w-60 flex-1">
          <label htmlFor="f-q" className="block text-sm font-medium">
            Partida o descripción
          </label>
          <input
            id="f-q"
            name="q"
            defaultValue={q}
            className="mt-1 w-full rounded-md border border-borde bg-white px-3 py-2"
          />
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Buscar
        </button>
      </form>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : visibles.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">No hay partidas para mostrar.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-borde bg-white">
          <table className="w-full text-sm">
            <caption className="sr-only">Saldo disponible de cada partida de gasto en {anio}</caption>
            <thead className="bg-fondo text-left">
              <tr>
                <th scope="col" className="px-3 py-2">
                  Partida
                </th>
                <th scope="col" className="px-3 py-2 text-right">
                  Crédito vigente
                </th>
                <th scope="col" className="px-3 py-2 text-right">
                  Afectado antes
                </th>
                <th scope="col" className="px-3 py-2 text-right">
                  Preventivas
                </th>
                <th scope="col" className="px-3 py-2 text-right">
                  Saldo
                </th>
                {edita && (
                  <th scope="col" className="px-3 py-2">
                    <span className="sr-only">Acciones</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-borde">
              {visibles.map((f) => (
                <tr key={f.partida}>
                  <td className="px-3 py-2">
                    <span className="block whitespace-nowrap">{f.partida_formateada}</span>
                    <span className="block text-xs text-suave">{f.descripcion}</span>
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(f.credito_vigente)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(f.afectado_previo)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(f.preventivas)}</td>
                  <td className="px-3 py-2 text-right font-medium whitespace-nowrap">{pesos(f.saldo)}</td>
                  {edita && (
                    <td className="px-3 py-2 text-right">
                      <EditarAfectado saldo={f} anio={anio} />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
