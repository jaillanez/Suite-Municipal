import { Search } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { EstadoProveedorEtiqueta } from '@/components/proveedores/Ficha';
import { ErrorApi, llamarApi, type EstadoProveedor, type ListadoProveedoresApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

export const metadata: Metadata = { title: 'Registro de proveedores' };

const FILTROS: { valor: EstadoProveedor | ''; etiqueta: string }[] = [
  { valor: 'presentada', etiqueta: 'Para revisar' },
  { valor: 'observada', etiqueta: 'Observadas' },
  { valor: 'inscripto', etiqueta: 'Inscriptos' },
  { valor: 'suspendido', etiqueta: 'Suspendidos' },
  { valor: 'rechazada', etiqueta: 'Rechazadas' },
  { valor: '', etiqueta: 'Todos' },
];

export default async function RegistroProveedores({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [resultado, parametros] = await Promise.all([sesionActual(), searchParams]);
  if (resultado.tipo !== 'ok') return null;
  if (!resultado.sesion.permisos.includes('revisar_proveedores')) {
    return (
      <p role="alert" className="mx-auto max-w-3xl rounded-md border border-borde bg-white p-4">
        No tenés permiso para revisar el registro de proveedores.
      </p>
    );
  }
  const estado = typeof parametros.estado === 'string' ? parametros.estado : 'presentada';
  const q = typeof parametros.q === 'string' ? parametros.q.slice(0, 100) : '';

  let listado: ListadoProveedoresApi | null = null;
  let error: string | null = null;
  try {
    const qs = new URLSearchParams();
    if (estado) qs.set('estado', estado);
    if (q) qs.set('q', q);
    listado = await llamarApi<ListadoProveedoresApi>(`/api/v1/proveedores?${qs.toString()}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el registro de proveedores.';
  }

  const total = (v: EstadoProveedor | '') =>
    listado ? (v ? listado.totales[v] : Object.values(listado.totales).reduce((a, b) => a + b, 0)) : null;

  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="text-2xl font-semibold">Registro de proveedores</h1>
      <p className="mt-1 text-suave">
        Inscripciones presentadas desde el formulario público. Solo los proveedores inscriptos pueden venderle al
        municipio o ser invitados a cotizar.
      </p>

      <nav aria-label="Filtrar por estado" className="mt-5 flex flex-wrap gap-2">
        {FILTROS.map((f) => {
          const activo = f.valor === estado;
          const qs = new URLSearchParams({ estado: f.valor, ...(q ? { q } : {}) });
          return (
            <Link
              key={f.valor || 'todos'}
              href={`/registro-proveedores?${qs.toString()}`}
              aria-current={activo ? 'page' : undefined}
              className={`rounded-full border px-3 py-1 text-sm ${
                activo ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
              }`}
            >
              {f.etiqueta}
              {total(f.valor) !== null && <span className="ml-1 text-suave">({total(f.valor)})</span>}
            </Link>
          );
        })}
      </nav>

      <form className="mt-4 flex gap-2" role="search">
        <input type="hidden" name="estado" value={estado} />
        <label htmlFor="buscar" className="sr-only">
          Buscar por razón social, nombre de fantasía o CUIT
        </label>
        <input
          id="buscar"
          name="q"
          defaultValue={q}
          maxLength={100}
          placeholder="Razón social, nombre de fantasía o CUIT"
          className="w-full max-w-md rounded-md border border-borde bg-white px-3 py-2"
        />
        <button type="submit" className="inline-flex items-center gap-1 rounded-md border border-borde bg-white px-3 py-2 text-sm">
          <Search aria-hidden className="size-4" />
          Buscar
        </button>
      </form>

      {error ? (
        <p role="alert" className="mt-6 rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : listado && listado.proveedores.length === 0 ? (
        <p className="mt-6 rounded-md border border-borde bg-white p-4 text-suave">No hay inscripciones con este filtro.</p>
      ) : listado ? (
        <ul className="mt-6 divide-y divide-borde rounded-lg border border-borde bg-white">
          {listado.proveedores.map((p) => (
            <li key={p.id}>
              <Link
                href={`/registro-proveedores/${p.id}`}
                className="flex flex-col gap-1 px-4 py-3 hover:bg-fondo sm:flex-row sm:items-center sm:justify-between"
              >
                <span>
                  <span className="block font-medium">{p.razon_social}</span>
                  <span className="block text-sm text-suave">
                    CUIT {p.cuit_formateado}
                    {p.nombre_fantasia ? ` · ${p.nombre_fantasia}` : ''}
                  </span>
                </span>
                <span className="flex flex-col items-start gap-1 sm:items-end">
                  <EstadoProveedorEtiqueta estado={p.estado} etiqueta={p.estado_etiqueta} />
                  <span className="text-xs text-suave">Último cambio: {fechaHora(p.actualizado_en)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
