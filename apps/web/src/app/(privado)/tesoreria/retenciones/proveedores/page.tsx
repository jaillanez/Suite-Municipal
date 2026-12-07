import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario } from '@/lib/fechas';
import { nombreConcepto, porcentaje, type ProveedorRetencionesApi, type TipoRetencionApi } from '@/lib/tesoreria';

import { BorrarExclusion, FormularioExclusion, FormularioFicha } from '../../AjustesRetenciones';
import { accesoTesoreria } from '../../datos';
import { Subsecciones } from '../Subsecciones';

export const metadata: Metadata = { title: 'Retenciones por proveedor' };

export default async function ProveedoresRetenciones({ searchParams }: { searchParams: Promise<{ buscar?: string }> }) {
  const { buscar = '' } = await searchParams;
  const resultado = await accesoTesoreria();
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!acceso.ve_retenciones) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Las retenciones las ven Tesorería, Contaduría, Auditoría y los administradores.
      </p>
    );
  }
  let tipos: TipoRetencionApi[] = [];
  let proveedores: ProveedorRetencionesApi[] | null = null;
  let error: string | null = null;
  try {
    tipos = (await llamarApi<TipoRetencionApi[]>('/api/v1/tesoreria/retenciones/tipos')).filter((t) => t.activa);
    proveedores = await llamarApi<ProveedorRetencionesApi[]>(
      `/api/v1/tesoreria/retenciones/proveedores?${new URLSearchParams({ buscar: buscar.slice(0, 100) })}`,
    );
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los proveedores.';
  }
  const tipoPorId = Object.fromEntries(tipos.map((t) => [t.id, t]));
  return (
    <div className="space-y-5">
      <Subsecciones actual="proveedores" />
      <section aria-labelledby="t-prov-ret" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-prov-ret" className="font-semibold">
          Proveedores: condición y certificados de exclusión
        </h2>
        <p className="mt-1 text-sm text-suave">
          La condición del proveedor (por ejemplo, inscripto o no inscripto en Ganancias) y su concepto habitual se usan
          al pagar, para no elegirlos cada vez. Un certificado de exclusión vigente reduce la retención en su
          porcentaje.
          {!acceso.administra && ' Los cargan Tesorería o un administrador.'}
        </p>
        <form method="get" className="mt-3 flex flex-wrap items-end gap-2" role="search">
          <div>
            <label htmlFor="pr-buscar" className="block text-sm font-medium">
              Buscar proveedor
            </label>
            <input
              id="pr-buscar"
              name="buscar"
              defaultValue={buscar}
              maxLength={100}
              placeholder="Razón social o CUIT"
              className="mt-1 w-72 max-w-full rounded-md border border-borde px-3 py-1.5 text-sm"
            />
          </div>
          <button type="submit" className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white">
            Buscar
          </button>
        </form>
        <p className="mt-2 text-xs text-suave">
          {buscar
            ? `Resultados para «${buscar}» (hasta 100).`
            : 'Sin búsqueda se muestran los proveedores que ya tienen algo cargado.'}
        </p>
      </section>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : proveedores && proveedores.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          {buscar ? 'No hay proveedores que coincidan.' : 'Todavía no hay fichas cargadas. Buscá un proveedor.'}
        </p>
      ) : (
        <ul className="space-y-3">
          {(proveedores ?? []).map((p) => (
            <li key={p.id} className="rounded-lg border border-borde bg-white p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 className="font-medium">{p.razon_social}</h3>
                  <p className="text-xs text-suave">
                    CUIT {p.cuit} · IVA {p.condicion_iva || '—'} · Ingresos Brutos {p.ingresos_brutos || '—'}
                  </p>
                </div>
                {acceso.administra && tipos.length > 0 && (
                  <FormularioExclusion proveedor={p} tipos={tipos} hoy={acceso.hoy} />
                )}
              </div>
              {tipos.length > 0 && (
                <ul className="mt-2 divide-y divide-borde rounded-md border border-borde text-sm">
                  {tipos.map((t) => {
                    const ficha = p.fichas.find((f) => f.tipo_id === t.id);
                    const cond = t.condiciones.find((c) => c.id === ficha?.condicion_id);
                    const conc = t.conceptos.find((c) => c.id === ficha?.concepto_id);
                    return (
                      <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                        <span>
                          <span className="font-medium">{t.nombre}:</span>{' '}
                          {cond ? (
                            <>
                              {cond.nombre}
                              {conc && ` · ${nombreConcepto(conc)}`}
                            </>
                          ) : (
                            <span className="text-suave">se elige en cada pago</span>
                          )}
                        </span>
                        {acceso.administra && <FormularioFicha proveedor={p} tipo={t} />}
                      </li>
                    );
                  })}
                </ul>
              )}
              {p.exclusiones.length > 0 && (
                <div className="mt-3">
                  <h4 className="text-sm font-medium">Certificados de exclusión</h4>
                  <ul className="mt-1 space-y-1 text-sm">
                    {p.exclusiones.map((e) => (
                      <li key={e.id} className="flex flex-wrap items-center gap-2">
                        <span>
                          {tipoPorId[e.tipo_id]?.nombre ?? 'Retención'} · n.º {e.numero} · {porcentaje(e.porcentaje)} ·{' '}
                          {e.hasta
                            ? `del ${fechaCalendario(e.desde)} al ${fechaCalendario(e.hasta)}`
                            : `desde el ${fechaCalendario(e.desde)}`}
                          {e.vigente ? (
                            <span className="ml-2 rounded bg-green-50 px-1.5 text-xs text-exito">Vigente hoy</span>
                          ) : (
                            <span className="ml-2 text-xs text-suave">(no vigente hoy)</span>
                          )}
                          {e.observaciones && <span className="block text-xs text-suave">{e.observaciones}</span>}
                        </span>
                        {acceso.administra && <BorrarExclusion proveedor={p} exclusion={e} />}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
