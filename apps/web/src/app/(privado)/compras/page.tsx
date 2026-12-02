import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { claseEstadoPedido, ESTADOS_PEDIDO, type PedidoResumenApi } from '@/lib/compras';
import { nombreOficina } from '@/lib/expedientes';
import { fechaCalendario } from '@/lib/fechas';

import { parametro, type Parametros } from '../expedientes/datos';
import { accesoCompras, oficinas } from './datos';

export const metadata: Metadata = { title: 'Pedidos de compra' };

export default async function Pedidos({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoCompras();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  const p = await searchParams;
  const estado = parametro(p, 'estado', 20);
  const todas = await oficinas();
  const of = (c: string) => nombreOficina(todas, c);

  let filas: PedidoResumenApi[] = [];
  let error: string | null = null;
  try {
    filas = await llamarApi<PedidoResumenApi[]>(
      `/api/v1/compras/pedidos${estado ? `?estado=${encodeURIComponent(estado)}` : ''}`,
    );
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los pedidos.';
  }
  const paraCotizar = filas.filter((f) => f.estado === 'confirmado' && f.expediente_en === acceso.oficina_compras);

  return (
    <div className="space-y-5">
      <p className="text-sm text-suave">
        Para armar un pedido, abrí el expediente en{' '}
        <Link href="/expedientes" className="text-marca-700 underline">
          Expedientes
        </Link>{' '}
        y tocá «Armar pedido». Acá ves los pedidos de los expedientes que pasaron por tu oficina.
      </p>
      {acceso.es_compras && paraCotizar.length > 0 && (
        <p role="status" className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Compras tiene {paraCotizar.length} {paraCotizar.length === 1 ? 'pedido' : 'pedidos'} para cotizar.
        </p>
      )}
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4">
        <div>
          <label htmlFor="f-estado" className="block text-sm font-medium">
            Estado
          </label>
          <select
            id="f-estado"
            name="estado"
            defaultValue={estado}
            className="mt-1 rounded-md border border-borde bg-white px-3 py-2"
          >
            {ESTADOS_PEDIDO.map((e) => (
              <option key={e.valor} value={e.valor}>
                {e.etiqueta}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Filtrar
        </button>
      </form>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : filas.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">No hay pedidos para mostrar.</p>
      ) : (
        <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
          {filas.map((f) => (
            <li key={f.id}>
              <Link
                href={`/compras/pedidos/${f.id}`}
                className="flex flex-col gap-1 px-4 py-3 hover:bg-fondo sm:flex-row sm:items-center sm:justify-between"
              >
                <span>
                  <span className="block font-medium">
                    Pedido n.º {f.numero}/{f.anio} · Expediente {f.expediente}
                  </span>
                  <span className="block text-sm">{f.asunto}</span>
                  <span className="block text-xs text-suave">
                    Pide {of(f.oficina_solicitante)} · {fechaCalendario(f.fecha)} · el expediente está en{' '}
                    {of(f.expediente_en)}
                  </span>
                </span>
                <span className={`self-start sm:self-center ${claseEstadoPedido(f.estado)}`}>
                  {f.estado_etiqueta}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
