import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { ArticuloApi } from '@/lib/compras';

import { parametro, type Parametros } from '../../expedientes/datos';
import { accesoCompras } from '../datos';
import { EditarArticulo, NuevoArticulo } from './Formularios';

export const metadata: Metadata = { title: 'Artículos de compras' };

export default async function Articulos({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoCompras();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const mantiene = resultado.acceso.es_compras || resultado.acceso.configura;
  const q = parametro(await searchParams, 'q');
  let filas: ArticuloApi[] = [];
  let error: string | null = null;
  try {
    filas = await llamarApi<ArticuloApi[]>(`/api/v1/compras/articulos${q ? `?q=${encodeURIComponent(q)}` : ''}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los artículos.';
  }
  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <p className="text-sm text-suave">
          Catálogo de artículos con el código que usa Compras en el cuadro comparativo.{' '}
          {mantiene ? 'Compras y los administradores lo mantienen.' : 'Lo mantiene Compras.'}
        </p>
        {mantiene && <NuevoArticulo />}
      </div>
      <form role="search" className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4">
        <div className="grow">
          <label htmlFor="ar-q" className="block text-sm font-medium">
            Código o descripción
          </label>
          <input id="ar-q" name="q" defaultValue={q} maxLength={100} className="mt-1 w-full rounded-md border border-borde px-3 py-2" />
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Buscar
        </button>
      </form>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : filas.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          {q ? 'No hay artículos que coincidan.' : 'Todavía no hay artículos cargados.'}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-borde bg-white">
          <table className="w-full text-sm">
            <thead className="bg-fondo text-left">
              <tr>
                <th scope="col" className="px-3 py-2">
                  Código
                </th>
                <th scope="col" className="px-3 py-2">
                  Descripción
                </th>
                <th scope="col" className="px-3 py-2">
                  Unidad
                </th>
                <th scope="col" className="px-3 py-2">
                  Estado
                </th>
                {mantiene && (
                  <th scope="col" className="px-3 py-2">
                    <span className="sr-only">Acciones</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-borde">
              {filas.map((a) => (
                <tr key={a.id}>
                  <td className="px-3 py-2 font-mono">{a.codigo}</td>
                  <td className="px-3 py-2">{a.descripcion}</td>
                  <td className="px-3 py-2">{a.unidad}</td>
                  <td className="px-3 py-2">{a.activo ? 'Activo' : 'De baja'}</td>
                  {mantiene && (
                    <td className="px-3 py-2 text-right">
                      <EditarArticulo articulo={a} />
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
