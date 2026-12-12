import { Search } from 'lucide-react';
import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { ExpedienteResumenApi } from '@/lib/expedientes';

import { accesoExpedientes, parametro, type Parametros } from '../datos';
import { ListaExpedientes } from '../Lista';

export const metadata: Metadata = { title: 'Buscar expedientes' };

const ESTADOS = [
  { valor: '', etiqueta: 'Todos' },
  { valor: 'en_oficina', etiqueta: 'En oficina' },
  { valor: 'en_pase', etiqueta: 'En pase, sin recibir' },
  { valor: 'archivado', etiqueta: 'Archivados' },
  { valor: 'agregado', etiqueta: 'Agregados a otro' },
];

export default async function Buscar({ searchParams }: { searchParams: Promise<Parametros> }) {
  const [resultado, p] = await Promise.all([accesoExpedientes(), searchParams]);
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  const q = parametro(p, 'q');
  const estado = parametro(p, 'estado', 12);
  const oficina = parametro(p, 'oficina', 12);

  let filas: ExpedienteResumenApi[] | null = null;
  let error: string | null = null;
  try {
    const qs = new URLSearchParams({ q, estado, oficina });
    filas = await llamarApi<ExpedienteResumenApi[]>(`/api/v1/expedientes?${qs.toString()}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos buscar los expedientes.';
  }

  return (
    <div>
      <form role="search" className="grid gap-3 rounded-lg border border-borde bg-white p-4 md:grid-cols-[2fr_1fr_1fr_auto] md:items-end">
        <div>
          <label htmlFor="b-q" className="block text-sm font-medium">
            Número o asunto
          </label>
          <input
            id="b-q"
            name="q"
            defaultValue={q}
            maxLength={100}
            placeholder="Por ejemplo 8192-D-2026 o insumos"
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />
        </div>
        <div>
          <label htmlFor="b-estado" className="block text-sm font-medium">
            Estado
          </label>
          <select id="b-estado" name="estado" defaultValue={estado} className="mt-1 w-full rounded-md border border-borde bg-white px-3 py-2">
            {ESTADOS.map((e) => (
              <option key={e.valor} value={e.valor}>
                {e.etiqueta}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="b-oficina" className="block text-sm font-medium">
            Dónde está
          </label>
          <select id="b-oficina" name="oficina" defaultValue={oficina} className="mt-1 w-full rounded-md border border-borde bg-white px-3 py-2">
            <option value="">Cualquier oficina</option>
            {acceso.oficinas.map((o) => (
              <option key={o.codigo} value={o.codigo}>
                {o.nombre}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="inline-flex items-center justify-center gap-1 rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          <Search aria-hidden className="size-4" />
          Buscar
        </button>
      </form>

      <div className="mt-5">
        {error ? (
          <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
            {error}
          </p>
        ) : filas ? (
          <>
            <p className="mb-2 text-sm text-suave" aria-live="polite">
              {filas.length === 100
                ? 'Se muestran los 100 más recientes: afiná la búsqueda para ver otros.'
                : `${filas.length} ${filas.length === 1 ? 'expediente' : 'expedientes'}.`}
            </p>
            <ListaExpedientes
              filas={filas.map((expediente) => ({ expediente }))}
              oficinas={acceso.oficinas}
              vacio="No hay expedientes con esos datos."
            />
          </>
        ) : null}
      </div>
    </div>
  );
}
