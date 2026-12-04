import type { Metadata } from 'next';

import { llamarApi } from '@/lib/api';
import { nombreOficina } from '@/lib/expedientes';
import { pesos } from '@/lib/presupuesto';
import {
  porcentaje,
  type CuentaApi,
  type NumeracionTesoreriaApi,
  type TipoRetencionApi,
} from '@/lib/tesoreria';

import { oficinas } from '../../compras/datos';
import { EditarConfiguracion, EditarNumero, FormularioCuenta, FormularioRetencion } from '../Ajustes';
import { accesoTesoreria } from '../datos';

export const metadata: Metadata = { title: 'Configuración de Tesorería' };

export default async function Configuracion() {
  const resultado = await accesoTesoreria();
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!(acceso.administra || acceso.es_contaduria)) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        La configuración la ven Tesorería, Contaduría y los administradores.
      </p>
    );
  }
  const [todas, tipos, cuentas, numeracion] = await Promise.all([
    oficinas(),
    llamarApi<TipoRetencionApi[]>('/api/v1/tesoreria/retenciones/tipos').catch(() => null),
    llamarApi<CuentaApi[]>('/api/v1/tesoreria/cuentas').catch(() => null),
    llamarApi<NumeracionTesoreriaApi>(`/api/v1/tesoreria/numeracion?anio=${acceso.anio}`).catch(() => null),
  ]);
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-numeros" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-numeros" className="font-semibold">
          Numeración {acceso.anio}
        </h2>
        <p className="mt-1 text-sm text-suave">
          Para seguir la numeración que se usa hoy (por ejemplo, la orden de pago 4487). La intervención concomitante usa
          la misma numeración que la preventiva: se fija en Gasto → Configuración.
        </p>
        {numeracion ? (
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próxima orden de pago</dt>
                <dd className="text-lg font-medium">n.º {numeracion.orden_pago}</dd>
              </div>
              {(acceso.es_contaduria || acceso.configura) && (
                <EditarNumero tipo="orden_pago" anio={acceso.anio} proximo={numeracion.orden_pago} />
              )}
            </div>
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próximo certificado de retención</dt>
                <dd className="text-lg font-medium">n.º {numeracion.certificado}</dd>
              </div>
              {acceso.administra && (
                <EditarNumero tipo="certificado" anio={acceso.anio} proximo={numeracion.certificado} />
              )}
            </div>
          </dl>
        ) : (
          <p role="alert" className="mt-3 text-sm text-error">
            No pudimos cargar la numeración.
          </p>
        )}
      </section>

      {acceso.administra && (
        <>
          <section aria-labelledby="t-retenciones" className="rounded-lg border border-borde bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="t-retenciones" className="font-semibold">
                Retenciones
              </h2>
              <FormularioRetencion />
            </div>
            <p className="mt-1 text-sm text-suave">
              Las que Tesorería practica al pagar. Se calculan sobre lo que el proveedor cobra en el mes: (acumulado del
              mes − mínimo) × alícuota − lo ya retenido en el mes.
            </p>
            {tipos === null ? (
              <p role="alert" className="mt-3 text-sm text-error">
                No pudimos cargar las retenciones.
              </p>
            ) : tipos.length === 0 ? (
              <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                Todavía no hay retenciones cargadas: los pagos se registran sin retener. Cargalas con la alícuota y el
                mínimo que usa Tesorería hoy.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-borde rounded-md border border-borde">
                {tipos.map((t) => (
                  <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                    <span>
                      <span className="block font-medium">
                        {t.nombre}
                        {!t.activa && <span className="ml-2 text-xs font-normal text-suave">(dada de baja)</span>}
                      </span>
                      <span className="block text-xs text-suave">
                        {t.organismo} · {porcentaje(t.alicuota)} ·{' '}
                        {Number(t.minimo_mensual) > 0 ? `mínimo mensual ${pesos(t.minimo_mensual)}` : 'sin mínimo'}
                      </span>
                    </span>
                    <FormularioRetencion tipo={t} />
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="t-cuentas" className="rounded-lg border border-borde bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="t-cuentas" className="font-semibold">
                Cuentas del municipio para pagar
              </h2>
              <FormularioCuenta />
            </div>
            {cuentas === null ? (
              <p role="alert" className="mt-3 text-sm text-error">
                No pudimos cargar las cuentas.
              </p>
            ) : cuentas.length === 0 ? (
              <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                Todavía no hay cuentas: sin al menos una, Tesorería no puede registrar pagos.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-borde rounded-md border border-borde">
                {cuentas.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                    <span>
                      <span className="block font-medium">
                        {c.banco} n.º {c.numero}
                        {!c.activa && <span className="ml-2 text-xs font-normal text-suave">(dada de baja)</span>}
                      </span>
                      {c.denominacion && <span className="block text-xs text-suave">{c.denominacion}</span>}
                    </span>
                    <FormularioCuenta cuenta={c} />
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="t-datos" className="rounded-lg border border-borde bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="t-datos" className="font-semibold">
                Tesorería y agente de retención
              </h2>
              <EditarConfiguracion acceso={acceso} oficinas={todas} />
            </div>
            <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-suave">Oficina que paga</dt>
                <dd>{nombreOficina(todas, acceso.oficina_tesoreria)}</dd>
              </div>
              <div>
                <dt className="text-suave">CUIT del municipio</dt>
                <dd>{acceso.cuit_agente || <span className="text-amber-900">Falta cargarlo</span>}</dd>
              </div>
              <div>
                <dt className="text-suave">N.º de agente en Rentas</dt>
                <dd>{acceso.inscripcion_agente || '—'}</dd>
              </div>
            </dl>
          </section>
        </>
      )}
    </div>
  );
}
