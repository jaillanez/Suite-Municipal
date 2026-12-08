import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { pesos } from '@/lib/presupuesto';
import {
  nombreConcepto,
  porcentaje,
  textoVigencia,
  type ReglaRetencionApi,
  type TipoRetencionApi,
} from '@/lib/tesoreria';

import { BorrarRegla, FormularioRegla } from '../../../../../AjustesRetenciones';
import { accesoTesoreria } from '../../../../../datos';
import { Subsecciones } from '../../../../Subsecciones';

export const metadata: Metadata = {
  title: 'Reglas de una versión de retención',
};

function Calculo({ r }: { r: ReglaRetencionApi }) {
  if (r.modo === 'no_retiene') return <span>No se retiene</span>;
  if (r.modo === 'alicuota') return <span>Alícuota {r.alicuota ? porcentaje(r.alicuota) : '—'}</span>;
  return (
    <span>
      Escala
      <ul className="text-xs text-suave">
        {r.tramos.map((t) => (
          <li key={t.desde}>
            {t.hasta ? `De ${pesos(t.desde)} a ${pesos(t.hasta)}` : `Más de ${pesos(t.desde)}`}: {pesos(t.fijo)} +{' '}
            {porcentaje(t.porcentaje)} del excedente
          </li>
        ))}
      </ul>
    </span>
  );
}

export default async function ReglasVersion({ params }: { params: Promise<{ id: string; version: string }> }) {
  const { id, version } = await params;
  const resultado = await accesoTesoreria();
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  const volver = (
    <Link href={`/tesoreria/retenciones/parametros/${encodeURIComponent(id)}`} className="underline">
      Volver a la retención
    </Link>
  );
  if (!acceso.ve_retenciones) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Las retenciones las ven Tesorería, Contaduría, Auditoría y los administradores.
      </p>
    );
  }
  let tipo: TipoRetencionApi;
  try {
    tipo = await llamarApi<TipoRetencionApi>(`/api/v1/tesoreria/retenciones/tipos/${encodeURIComponent(id)}`);
  } catch (e) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        {e instanceof ErrorApi ? e.message : 'No pudimos cargar la retención.'} {volver}
      </p>
    );
  }
  const v = tipo.versiones.find((x) => x.id === version);
  if (!v) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        La versión no existe. {volver}
      </p>
    );
  }
  const editable = acceso.administra && v.usos === 0;
  const concepto = Object.fromEntries(tipo.conceptos.map((c) => [c.id, nombreConcepto(c)]));
  const condicion = Object.fromEntries(tipo.condiciones.map((c) => [c.id, c.nombre]));
  const reglas = [...v.reglas].sort((a, b) =>
    `${concepto[a.concepto_id]}|${condicion[a.condicion_id]}`.localeCompare(
      `${concepto[b.concepto_id]}|${condicion[b.condicion_id]}`,
      'es',
      { numeric: true },
    ),
  );
  return (
    <div className="space-y-5">
      <Subsecciones actual="parametros" />
      <section aria-labelledby="t-reglas" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 id="t-reglas" className="font-semibold">
              {tipo.nombre}: reglas de la versión {textoVigencia(v.desde, v.hasta)}
            </h2>
            <p className="text-sm text-suave">
              {tipo.organismo}
              {v.norma && ` · ${v.norma}`}
            </p>
          </div>
          {editable && <FormularioRegla tipo={tipo} version={v} />}
        </div>
        {v.usos > 0 ? (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
            Esta versión ya se usó en {v.usos} retención(es): sus reglas no cambian. Si cambió la norma, agregá una
            versión nueva desde la fecha en que rige; copia estas reglas.
          </p>
        ) : (
          <p className="mt-1 text-sm text-suave">
            Una regla por cada concepto y condición del proveedor que corresponda. Al pagar, si falta la regla de la
            combinación elegida, el pago no se registra hasta cargarla.
          </p>
        )}
        {reglas.length === 0 ? (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            Esta versión no tiene reglas: mientras sea la vigente, no se retiene.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto rounded-md border border-borde">
            <table className="w-full text-sm">
              <caption className="sr-only">Reglas de la versión</caption>
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Concepto
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Condición
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Cálculo
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    No sujeto mensual
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Mínimo de retención
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Tope por pago
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Sobre
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Cuenta
                  </th>
                  {editable && (
                    <th scope="col" className="px-3 py-2">
                      <span className="sr-only">Acciones</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {reglas.map((r) => {
                  const nombre = `${concepto[r.concepto_id] ?? ''} · ${condicion[r.condicion_id] ?? ''}`;
                  const noRetiene = r.modo === 'no_retiene';
                  return (
                    <tr key={r.id}>
                      <td className="px-3 py-2">{concepto[r.concepto_id]}</td>
                      <td className="px-3 py-2">{condicion[r.condicion_id]}</td>
                      <td className="px-3 py-2">
                        <Calculo r={r} />
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        {noRetiene ? '—' : pesos(r.minimo_no_sujeto)}
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        {noRetiene ? '—' : pesos(r.minimo_retencion)}
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">{r.tope ? pesos(r.tope) : 'sin tope'}</td>
                      <td className="px-3 py-2">{r.base_etiqueta}</td>
                      <td className="px-3 py-2">
                        {noRetiene ? (
                          '—'
                        ) : (
                          <>
                            {r.acumula ? 'Acumula el mes' : 'Pago por pago'}
                            {Number(r.base_minima) > 0 && (
                              <span className="block text-suave">si el pago llega a {pesos(r.base_minima)}</span>
                            )}
                            {Number(r.umbral_mensual) > 0 && (
                              <span className="block text-suave">si el mes supera {pesos(r.umbral_mensual)}</span>
                            )}
                          </>
                        )}
                      </td>
                      {editable && (
                        <td className="px-3 py-2">
                          <span className="flex flex-wrap gap-2">
                            <FormularioRegla tipo={tipo} version={v} regla={r} />
                            <BorrarRegla tipo={tipo} version={v} regla={r} nombre={nombre} />
                          </span>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <p className="text-sm print:hidden">{volver}</p>
    </div>
  );
}
