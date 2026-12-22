import { resumenRegla, type TipoCargadoApi } from '@/lib/compras';
import { fechaCalendario } from '@/lib/fechas';

import { AgregarTipo, CargarValores, EditarTipo, QuitarValores } from './FormulariosTipos';

/** Los tipos de contratación con sus topes, mínimos, pliego y garantías, cada uno con su fecha. */
export function TiposDeContratacion({ tipos, hoy }: { tipos: TipoCargadoApi[] | null; hoy: string }) {
  const controla = tipos?.some((t) => t.activa && (t.vigente?.tope || t.vigente?.sin_tope));
  return (
    <section aria-labelledby="t-tipos" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="t-tipos" className="font-semibold">
          Tipos de contratación
        </h2>
        <AgregarTipo />
      </div>
      {tipos === null ? (
        <p role="alert" className="mt-3 text-sm text-error">
          No pudimos cargar los tipos de contratación. Probá de nuevo en unos minutos.
        </p>
      ) : (
        <>
          {!controla && (
            <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              Todavía no hay topes cargados: el sistema no controla importes ni sugiere el tipo. Cargalos con
              «Cargar valores», con la fecha desde la que rigen.
            </p>
          )}
          <ul className="mt-3 divide-y divide-borde rounded-md border border-borde">
            {tipos.map((t) => (
              <li key={t.id} className="p-3 text-sm">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <h3 className="font-medium">
                      {t.nombre}
                      {!t.activa && <span className="ml-2 text-xs font-normal text-suave">(dado de baja)</span>}
                    </h3>
                    <p className="mt-1 text-suave">
                      {t.vigente ? resumenRegla(t.vigente).join(' · ') : 'Sin valores que rijan hoy.'}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <EditarTipo forma={t} />
                    {t.activa && <CargarValores key={JSON.stringify(t.vigente)} tipo={t} base={t.vigente} corregir={false} hoy={hoy} />}
                  </div>
                </div>
                {t.reglas.length > 0 && (
                  <details className="mt-2">
                    <summary className="cursor-pointer text-marca-700">Valores por fecha ({t.reglas.length})</summary>
                    <ul className="mt-2 divide-y divide-borde border-t border-borde">
                      {t.reglas.map((r) => (
                        <li
                          key={r.vigente_desde}
                          className="flex flex-col gap-2 py-2 sm:flex-row sm:items-center sm:justify-between"
                        >
                          <p>
                            <span className="font-medium">Desde el {fechaCalendario(r.vigente_desde)}</span>
                            {r.vigente_desde === t.vigente?.vigente_desde && ' (rige hoy)'}
                            {r.vigente_desde > hoy && ' (todavía no rige)'}: {resumenRegla(r).join(' · ')}
                          </p>
                          <div className="flex gap-2">
                            <CargarValores key={JSON.stringify(r)} tipo={t} base={r} corregir hoy={hoy} />
                            <QuitarValores tipo={t} regla={r} />
                          </div>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
