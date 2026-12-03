import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario } from '@/lib/fechas';
import type { FilaPreventivaApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { parametro, type Parametros } from '../expedientes/datos';
import { accesoGasto } from './datos';

export const metadata: Metadata = { title: 'Preventivas' };

export default async function Preventivas({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoGasto();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const p = await searchParams;
  const elegido = Number(parametro(p, 'anio', 4));
  const anio = Number.isInteger(elegido) && elegido >= 2000 ? elegido : resultado.acceso.anio;
  let filas: FilaPreventivaApi[] = [];
  let error: string | null = null;
  try {
    filas = await llamarApi<FilaPreventivaApi[]>(`/api/v1/gasto/preventivas?anio=${anio}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las preventivas.';
  }
  return (
    <div className="space-y-5">
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4">
        <div>
          <label htmlFor="f-anio" className="block text-sm font-medium">
            Año
          </label>
          <input
            id="f-anio"
            name="anio"
            inputMode="numeric"
            pattern="\d{4}"
            defaultValue={anio}
            className="mt-1 w-28 rounded-md border border-borde bg-white px-3 py-2"
          />
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Ver
        </button>
      </form>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : filas.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          No hay preventivas de {anio} en expedientes de tu oficina. Contaduría las emite desde el pedido de compra
          adjudicado.
        </p>
      ) : (
        <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
          {filas.map((f) => (
            <li key={`${f.anio}-${f.numero}`}>
              <Link
                href={`/compras/pedidos/${f.pedido_id}`}
                className="flex flex-col gap-1 px-4 py-3 hover:bg-fondo sm:flex-row sm:items-center sm:justify-between"
              >
                <span>
                  <span className="block font-medium">
                    Preventiva n.º {f.numero}/{f.anio} · Expediente {f.expediente}
                  </span>
                  <span className="block text-sm">{f.asunto}</span>
                  <span className="block text-xs text-suave">
                    {fechaCalendario(f.fecha)} · {pesos(f.importe)}
                  </span>
                </span>
                <span
                  className={`self-start rounded px-2 py-0.5 text-xs font-medium sm:self-center ${
                    f.anulada
                      ? 'bg-fondo text-suave'
                      : f.paso === 'autorizado'
                        ? 'bg-green-50 text-exito'
                        : 'bg-amber-50 text-amber-900'
                  }`}
                >
                  {f.paso_etiqueta}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
