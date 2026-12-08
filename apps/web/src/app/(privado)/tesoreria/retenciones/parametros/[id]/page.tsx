import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import {
  ACCIONES_HISTORIAL,
  CAMPOS_HISTORIAL,
  MODOS,
  nombreConcepto,
  porcentaje,
  textoVigencia,
  type CambioRetencionApi,
  type ItemRetencionApi,
  type TipoRetencionApi,
} from '@/lib/tesoreria';

import { BorrarVersion, FormularioVersion } from '../../../Ajustes';
import { FormularioItem } from '../../../AjustesRetenciones';
import { accesoTesoreria } from '../../../datos';
import { Subsecciones } from '../../Subsecciones';

export const metadata: Metadata = {
  title: 'Conceptos, versiones y reglas de una retención',
};

function Items({
  tipo,
  clase,
  items,
  administra,
}: {
  tipo: TipoRetencionApi;
  clase: 'concepto' | 'condicion';
  items: ItemRetencionApi[];
  administra: boolean;
}) {
  const titulo = clase === 'concepto' ? 'Conceptos' : 'Condiciones del proveedor';
  return (
    <section aria-labelledby={`t-${clase}`} className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={`t-${clase}`} className="font-semibold">
          {titulo}
        </h2>
        {administra && <FormularioItem tipo={tipo} clase={clase} />}
      </div>
      <p className="mt-1 text-sm text-suave">
        {clase === 'concepto'
          ? 'El tipo de pago según la norma (en Ganancias, con su código de régimen). El acumulado del mes se cuenta por concepto.'
          : 'La situación del proveedor que cambia la retención (por ejemplo, inscripto o no inscripto). Se carga en la ficha de cada proveedor.'}
      </p>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-amber-900">Todavía no hay ninguno.</p>
      ) : (
        <ul className="mt-2 divide-y divide-borde rounded-md border border-borde">
          {items.map((i) => (
            <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
              <span>
                {clase === 'concepto' ? nombreConcepto(i) : i.nombre}
                {!i.activo && <span className="ml-2 text-xs text-suave">(dado de baja)</span>}
              </span>
              {administra && <FormularioItem tipo={tipo} clase={clase} item={i} />}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const ETIQUETA_BASE: Record<string, string> = { total: 'Total de la factura', sin_iva: 'Importe sin IVA', iva: 'Solo el IVA' };

/** Un valor del historial, legible (fechas dd/mm/aaaa, alícuota en %, base con su nombre). */
function valor(campo: string, v: string | null, nombres: Record<string, string>): string {
  if (v === null || v === '') return campo === 'hasta' ? 'sin fin' : '—';
  if (campo === 'desde' || campo === 'hasta') return fechaCalendario(v);
  if (campo === 'alicuota') return porcentaje(v);
  if (['minimo_mensual', 'minimo_no_sujeto', 'minimo_retencion', 'tope', 'base_minima', 'umbral_mensual'].includes(campo))
    return pesos(v);
  if (campo === 'porcentaje') return porcentaje(v);
  if (campo === 'modo') return MODOS.find((m) => m.valor === v)?.etiqueta ?? v;
  if (campo === 'concepto_id' || campo === 'condicion_id') return nombres[v] ?? v;
  if (campo === 'base') return ETIQUETA_BASE[v] ?? v;
  if (campo === 'activa' || campo === 'activo' || campo === 'acumula') return v === 'True' ? 'sí' : 'no';
  return v;
}

function Detalle({ c, nombres }: { c: CambioRetencionApi; nombres: Record<string, string> }) {
  const campos = [...new Set([...Object.keys(c.anterior), ...Object.keys(c.nueva)])];
  return (
    <ul className="mt-1 space-y-0.5 text-xs">
      {campos.map((k) => {
        const antes = k in c.anterior ? valor(k, c.anterior[k] ?? null, nombres) : null;
        const despues = k in c.nueva ? valor(k, c.nueva[k] ?? null, nombres) : null;
        return (
          <li key={k}>
            <span className="text-suave">{CAMPOS_HISTORIAL[k] ?? k}:</span>{' '}
            {antes !== null && despues !== null ? (
              <>
                {antes} → <strong>{despues}</strong>
              </>
            ) : despues !== null ? (
              <strong>{despues}</strong>
            ) : (
              <span className="line-through">{antes}</span>
            )}
          </li>
        );
      })}
      {c.motivo && <li className="text-suave">{c.motivo}</li>}
    </ul>
  );
}

export default async function VersionesRetencion({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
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
  let tipo: TipoRetencionApi;
  let cambios: CambioRetencionApi[] | null = null;
  try {
    tipo = await llamarApi<TipoRetencionApi>(`/api/v1/tesoreria/retenciones/tipos/${encodeURIComponent(id)}`);
  } catch (e) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        {e instanceof ErrorApi ? e.message : 'No pudimos cargar la retención.'}{' '}
        <Link href="/tesoreria/retenciones/parametros" className="underline">
          Volver a las retenciones
        </Link>
      </p>
    );
  }
  try {
    cambios = await llamarApi<CambioRetencionApi[]>(
      `/api/v1/tesoreria/retenciones/tipos/${encodeURIComponent(id)}/historial`,
    );
  } catch {
    cambios = null;
  }
  const nombres: Record<string, string> = Object.fromEntries([
    ...tipo.conceptos.map((c) => [c.id, nombreConcepto(c)]),
    ...tipo.condiciones.map((c) => [c.id, c.nombre]),
  ]);
  return (
    <div className="space-y-5">
      <Subsecciones actual="parametros" />
      <div className="grid gap-5 lg:grid-cols-2">
        <Items tipo={tipo} clase="concepto" items={tipo.conceptos} administra={acceso.administra} />
        <Items tipo={tipo} clase="condicion" items={tipo.condiciones} administra={acceso.administra} />
      </div>
      <section aria-labelledby="t-versiones" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 id="t-versiones" className="font-semibold">
              {tipo.nombre}: versiones
              {!tipo.activa && <span className="ml-2 text-xs font-normal text-suave">(dada de baja)</span>}
            </h2>
            <p className="text-sm text-suave">{tipo.organismo}</p>
          </div>
          {acceso.administra && <FormularioVersion tipo={tipo} hoy={acceso.hoy} />}
        </div>
        <p className="mt-1 text-sm text-suave">
          Cada pago usa la versión vigente a la fecha del pago y queda con ella aunque después se agregue otra. Una
          versión usada en pagos no cambia sus reglas ni su fecha de inicio. Al agregar una versión se copian las reglas
          de la última, para cambiar solo lo que cambió la norma.
        </p>
        {tipo.versiones.length === 0 ? (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            No tiene versiones: no se retiene.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto rounded-md border border-borde">
            <table className="w-full text-sm">
              <caption className="sr-only">Versiones de {tipo.nombre}</caption>
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Vigencia
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Reglas
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Norma
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Uso
                  </th>
                  {acceso.administra && (
                    <th scope="col" className="px-3 py-2">
                      <span className="sr-only">Acciones</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {tipo.versiones.map((v) => (
                  <tr key={v.id} className={tipo.vigente?.id === v.id ? 'bg-green-50' : undefined}>
                    <td className="px-3 py-2">
                      <span className="block whitespace-nowrap">{textoVigencia(v.desde, v.hasta)}</span>
                      {tipo.vigente?.id === v.id && <span className="text-xs font-medium text-exito">Vigente hoy</span>}
                      {v.observaciones && <span className="block text-xs text-suave">{v.observaciones}</span>}
                    </td>
                    <td className="px-3 py-2">
                      <Link
                        href={`/tesoreria/retenciones/parametros/${tipo.id}/versiones/${v.id}`}
                        className="whitespace-nowrap text-marca-700 underline"
                      >
                        {v.reglas.length === 0 ? 'Sin reglas' : `${v.reglas.length} regla(s)`}
                        <span className="sr-only"> de la versión {textoVigencia(v.desde, v.hasta)}</span>
                      </Link>
                      {v.reglas.length === 0 && <span className="block text-xs text-amber-900">No se retiene</span>}
                    </td>
                    <td className="px-3 py-2">{v.norma || <span className="text-suave">—</span>}</td>
                    <td className="px-3 py-2 text-xs">
                      {v.usos > 0 ? (
                        <>
                          {v.usos} retención(es)
                          {v.primer_pago && v.ultimo_pago && (
                            <span className="block text-suave">
                              pagos del {fechaCalendario(v.primer_pago)} al {fechaCalendario(v.ultimo_pago)}
                            </span>
                          )}
                        </>
                      ) : (
                        <span className="text-suave">Sin uso</span>
                      )}
                      <span className="block text-suave">Cargó {v.creada_por}</span>
                    </td>
                    {acceso.administra && (
                      <td className="px-3 py-2">
                        <span className="flex flex-wrap gap-2">
                          <FormularioVersion tipo={tipo} version={v} hoy={acceso.hoy} />
                          {v.usos === 0 && <BorrarVersion tipo={tipo} version={v} />}
                        </span>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="t-historial" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-historial" className="font-semibold">
          Historial de cambios
        </h2>
        {cambios === null ? (
          <p role="alert" className="mt-2 text-sm text-error">
            No pudimos cargar el historial.
          </p>
        ) : cambios.length === 0 ? (
          <p className="mt-2 text-sm text-suave">Sin cambios registrados.</p>
        ) : (
          <ol className="mt-3 divide-y divide-borde text-sm">
            {cambios.map((c, n) => (
              <li key={`${c.ocurrido_en}-${n}`} className="py-2">
                <span className="font-medium">{ACCIONES_HISTORIAL[c.accion] ?? c.accion}</span>
                <span className="text-suave">
                  {' '}
                  · {fechaHora(c.ocurrido_en)} · {c.quien}
                </span>
                <Detalle c={c} nombres={nombres} />
              </li>
            ))}
          </ol>
        )}
      </section>
      <Link href="/tesoreria/retenciones/parametros" className="text-sm underline print:hidden">
        Volver a las retenciones
      </Link>
    </div>
  );
}
