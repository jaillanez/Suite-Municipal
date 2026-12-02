import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { CuentaApi } from '@/lib/contabilidad';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

import { FormularioCuenta } from './FormularioCuenta';
import { ImportarCuentas } from './ImportarCuentas';

export const metadata: Metadata = { title: 'Cuentas patrimoniales' };

export default async function PlanDeCuentas() {
  const resultado = await sesionActual();
  if (resultado.tipo !== 'ok') return null;
  const puedeEditar = resultado.sesion.permisos.includes('administrar_contabilidad');

  let cuentas: CuentaApi[] = [];
  let error: string | null = null;
  try {
    cuentas = await llamarApi<CuentaApi[]>('/api/v1/contabilidad/cuentas');
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las cuentas patrimoniales.';
  }
  const imputables = cuentas.filter((c) => c.imputable && c.activo).length;

  return (
    <section aria-labelledby="t-plan">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-plan" className="text-lg font-semibold">
            Cuentas patrimoniales
          </h2>
          <p className="text-sm text-suave">
            Cuentas de activo, pasivo y patrimonio para los asientos de partida doble (siguiente etapa). No están en
            suite-tarjeta. Las imputables reciben movimientos; las demás solo agrupan.
          </p>
        </div>
        {puedeEditar && !error && (
          <div className="flex flex-wrap gap-2">
            <ImportarCuentas />
            <FormularioCuenta cuentas={cuentas} />
          </div>
        )}
      </div>

      {error ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : cuentas.length === 0 ? (
        <div className="mt-5 rounded-lg border border-borde bg-white p-4">
          <p className="font-medium">Todavía no hay cuentas cargadas.</p>
          <p className="mt-1 text-sm text-suave">
            No hace falta cargarlas todavía: se usan cuando se habiliten los asientos.{' '}
            {puedeEditar
              ? 'Podés importarlo desde una planilla CSV o agregar las cuentas una por una.'
              : 'Lo carga el área de contabilidad.'}
          </p>
        </div>
      ) : (
        <>
          <p className="mt-5 text-sm text-suave">
            {cuentas.length} cuentas · {imputables} imputables en uso
          </p>
          <ul className="mt-2 divide-y divide-borde rounded-lg border border-borde bg-white">
            {cuentas.map((c) => (
              <li key={c.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0" style={{ paddingLeft: `${Math.min(c.nivel - 1, 6) * 1.25}rem` }}>
                  <p
                    className={`${c.imputable ? '' : 'font-semibold'} ${c.activo ? '' : 'text-suave line-through'}`}
                  >
                    <span className="mr-2 font-mono text-sm">{c.codigo}</span>
                    {c.nombre}
                  </p>
                  <p className="mt-1 flex flex-wrap gap-2 text-xs">
                    <span className="rounded bg-fondo px-2 py-0.5">{c.imputable ? 'Imputable' : 'Agrupa'}</span>
                    {!c.activo && <span className="rounded bg-fondo px-2 py-0.5">Dada de baja</span>}
                    <span className="text-suave">
                      Última modificación: {fechaHora(c.actualizado_en)} por {c.actualizado_por}
                    </span>
                  </p>
                </div>
                {puedeEditar && (
                  <div className="shrink-0">
                    <FormularioCuenta cuenta={c} cuentas={cuentas} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
