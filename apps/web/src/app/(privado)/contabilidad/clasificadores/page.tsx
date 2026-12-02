import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { ObjetoGastoApi, SectorApi } from '@/lib/contabilidad';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

import { FormularioCatalogo } from './FormularioCatalogo';

export const metadata: Metadata = { title: 'Objetos del gasto y sectores' };

export default async function Clasificadores() {
  const resultado = await sesionActual();
  if (resultado.tipo !== 'ok') return null;
  const puedeEditar = resultado.sesion.permisos.includes('administrar_contabilidad');

  let objetos: ObjetoGastoApi[] = [];
  let sectores: SectorApi[] = [];
  let error: string | null = null;
  try {
    [objetos, sectores] = await Promise.all([
      llamarApi<ObjetoGastoApi[]>('/api/v1/contabilidad/objetos-gasto'),
      llamarApi<SectorApi[]>('/api/v1/contabilidad/sectores'),
    ]);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los clasificadores.';
  }
  if (error) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {error}
      </p>
    );
  }

  return (
    <div className="grid gap-6">
      <section aria-labelledby="t-objetos" className="rounded-lg border border-borde bg-white">
        <div className="flex flex-col gap-3 border-b border-borde px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 id="t-objetos" className="font-semibold">
              Objetos del gasto
            </h2>
            <p className="text-sm text-suave">Agrupan las partidas de gastos por sus primeros 5 dígitos.</p>
          </div>
          {puedeEditar && <FormularioCatalogo tipo="objeto" />}
        </div>
        <ul className="divide-y divide-borde">
          {objetos.map((o) => (
            <li key={o.prefijo} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className={`font-medium ${o.activo ? '' : 'text-suave line-through'}`}>
                  <span className="mr-2 font-mono text-sm">{o.prefijo_formateado}</span>
                  {o.nombre}
                </p>
                <p className="text-xs text-suave">
                  <Link href={`/contabilidad/partidas?objeto=${o.prefijo}`} className="text-marca-700 underline">
                    Ver sus partidas
                  </Link>{' '}
                  · {o.activo ? '' : 'Dado de baja · '}Última modificación: {fechaHora(o.actualizado_en)} por{' '}
                  {o.actualizado_por}
                </p>
              </div>
              {puedeEditar && (
                <FormularioCatalogo
                  tipo="objeto"
                  registro={{ codigo: o.prefijo, codigoVisible: o.prefijo_formateado, nombre: o.nombre, activo: o.activo }}
                />
              )}
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="t-sectores" className="rounded-lg border border-borde bg-white">
        <div className="flex flex-col gap-3 border-b border-borde px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 id="t-sectores" className="font-semibold">
              Sectores
            </h2>
            <p className="text-sm text-suave">
              Áreas del municipio a las que se asignan las partidas directas.
            </p>
          </div>
          {puedeEditar && <FormularioCatalogo tipo="sector" />}
        </div>
        <ul className="divide-y divide-borde">
          {sectores.map((s) => (
            <li key={s.codigo} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className={`font-medium ${s.activo ? '' : 'text-suave line-through'}`}>
                  {s.nombre} <span className="font-mono text-sm text-suave">({s.codigo})</span>
                </p>
                <p className="text-xs text-suave">
                  <Link href={`/contabilidad/partidas?sector=${s.codigo}`} className="text-marca-700 underline">
                    Ver sus partidas
                  </Link>{' '}
                  · {s.activo ? '' : 'Dado de baja · '}Última modificación: {fechaHora(s.actualizado_en)} por{' '}
                  {s.actualizado_por}
                </p>
              </div>
              {puedeEditar && (
                <FormularioCatalogo
                  tipo="sector"
                  registro={{ codigo: s.codigo, codigoVisible: s.codigo, nombre: s.nombre, activo: s.activo }}
                />
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
