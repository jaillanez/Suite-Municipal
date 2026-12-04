import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import { claseEtapa, type FilaOrdenApi } from '@/lib/tesoreria';

import { parametro, type Parametros } from '../expedientes/datos';
import { accesoTesoreria } from './datos';

export const metadata: Metadata = { title: 'Órdenes de pago' };

const FILTROS = [
  { valor: '', etiqueta: 'Todas' },
  { valor: 'pendientes', etiqueta: 'Sin terminar' },
  { valor: 'pagada', etiqueta: 'Pagadas' },
  { valor: 'anulada', etiqueta: 'Anuladas' },
] as const;

export default async function Ordenes({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoTesoreria();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const p = await searchParams;
  const elegido = Number(parametro(p, 'anio', 4));
  const anio = Number.isInteger(elegido) && elegido >= 2000 ? elegido : resultado.acceso.anio;
  const filtro = parametro(p, 'estado', 12);
  let filas: FilaOrdenApi[] = [];
  let error: string | null = null;
  try {
    filas = await llamarApi<FilaOrdenApi[]>(`/api/v1/tesoreria/ordenes?anio=${anio}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las órdenes de pago.';
  }
  const visibles = filas.filter((f) =>
    filtro === 'pendientes'
      ? !f.anulada && f.etapa !== 'pagada'
      : filtro === 'pagada'
        ? f.etapa === 'pagada'
        : filtro === 'anulada'
          ? f.anulada
          : true,
  );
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
        <div>
          <label htmlFor="f-estado" className="block text-sm font-medium">
            Estado
          </label>
          <select
            id="f-estado"
            name="estado"
            defaultValue={filtro}
            className="mt-1 rounded-md border border-borde bg-white px-3 py-2"
          >
            {FILTROS.map((f) => (
              <option key={f.valor} value={f.valor}>
                {f.etiqueta}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Ver
        </button>
      </form>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : visibles.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          No hay órdenes de pago de {anio} {filtro ? 'con ese estado ' : ''}en expedientes de tu oficina. Contaduría las
          emite desde el pedido de compra, después del compromiso de gastos.
        </p>
      ) : (
        <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
          {visibles.map((f) => (
            <li key={f.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <Link href={`/compras/pedidos/${f.pedido_id}`} className="hover:underline">
                <span className="block font-medium">
                  Orden de pago n.º {f.numero}/{f.anio} · Expediente {f.expediente}
                </span>
                <span className="block text-sm">{f.asunto}</span>
                <span className="block text-xs text-suave">
                  {fechaCalendario(f.fecha)} · {pesos(f.importe)}
                </span>
              </Link>
              <span className="flex flex-wrap items-center gap-2 self-start sm:self-center">
                <span className={`rounded px-2 py-0.5 text-xs font-medium ${claseEtapa(f.etapa)}`}>
                  {f.etapa_etiqueta}
                </span>
                <Link href={`/tesoreria/ordenes/${f.id}`} className="text-sm text-marca-700 underline">
                  Ver para imprimir
                  <span className="sr-only"> la orden n.º {f.numero}</span>
                </Link>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
