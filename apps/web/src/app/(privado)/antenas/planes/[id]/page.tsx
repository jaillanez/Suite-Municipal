import type { Metadata } from 'next';
import Link from 'next/link';

import { MARCA_PLAN, type PlanApi } from '@/lib/antenas';
import { fechaCalendario } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../../../presupuesto/Accion';
import { Imprimir } from '../../../tesoreria/Imprimir';
import { bajaPlan, emitirCuota } from '../../acciones';
import { ANTENAS, leer } from '../../datos';
import { ErrorDeCarga, Estado } from '../../Partes';

export const metadata: Metadata = { title: 'Plan de pago · Antenas' };

/** El plan, para imprimir y firmar, y desde donde se emite la boleta de cada cuota. */
export default async function Plan({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [r, municipio] = await Promise.all([
    leer<PlanApi>(`${ANTENAS}/planes/${encodeURIComponent(id)}`, 'No pudimos cargar el plan.'),
    datosMunicipio(),
  ]);
  if (!r.ok) return <ErrorDeCarga mensaje={r.mensaje} />;
  const d = r.datos;
  const p = d.plan;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href={`/antenas/contribuyentes/${d.titular.id}?ver=planes`} className="text-sm text-marca-700 underline">
          Volver al contribuyente
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <Estado marca={MARCA_PLAN[p.situacion]} />
          {d.puede_baja && (
            <Accion
              accion={bajaPlan}
              ocultos={{ id: p.id }}
              texto="Dar de baja"
              titulo={`Dar de baja el plan ${p.numero}`}
              descripcion={
                p.pagadas
                  ? 'El capital de las cuotas sin pagar vuelve a ser deuda vencida.'
                  : 'No hay cuotas pagas: la deuda vuelve como estaba antes del plan.'
              }
              observacion="obligatoria"
              etiquetaObservacion="Motivo"
              variante="peligro"
            />
          )}
          <Imprimir />
        </div>
      </div>
      <article className="mx-auto max-w-3xl rounded-lg border border-borde bg-white p-5 text-sm print:border-0 print:p-0">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-borde pb-3">
          <div>
            <p className="text-base font-semibold uppercase">Municipalidad{municipio ? ` de ${municipio.nombre}` : ''}</p>
            <p>Antenas · Plan de pago</p>
          </div>
          <div className="sm:text-right">
            <p className="text-lg font-semibold">{p.numero}</p>
            <p>Fecha {fechaCalendario(p.fecha)}</p>
          </div>
        </header>
        {d.baja_el && (
          <p role="alert" className="mt-3 rounded-md border border-error/40 p-2 font-medium text-error">
            DADO DE BAJA el {fechaCalendario(d.baja_el)}. {d.motivo_baja}
          </p>
        )}
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <div>
            <p className="font-medium">{d.titular.nombre}</p>
            <p>CUIT {d.titular.cuit}</p>
            {d.titular.domicilio && <p>{d.titular.domicilio}</p>}
          </div>
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 tabular-nums">
            <dt>Deuda</dt>
            <dd className="text-right">{pesos(d.capital)}</dd>
            <dt>Interés por mora</dt>
            <dd className="text-right">{pesos(d.interes_mora)}</dd>
            {Number(d.quita) > 0 && (
              <>
                <dt>Quita</dt>
                <dd className="text-right">−{pesos(d.quita)}</dd>
              </>
            )}
            <dt className="font-semibold">Total{Number(d.tasa) > 0 && `, al ${pesos(d.tasa).replace('$ ', '')} % anual`}</dt>
            <dd className="text-right font-semibold">{pesos(p.total)}</dd>
          </dl>
        </div>
        <details className="mt-3" open={d.deuda.length <= 3}>
          <summary className="cursor-pointer font-medium">Deuda incluida ({d.deuda.length})</summary>
          <ul className="mt-1 list-disc pl-5 text-suave">
            {d.deuda.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </details>
        <table className="mt-3 w-full">
          <thead className="border-b border-borde text-left">
            <tr>
              <th className="py-1.5">Cuota</th>
              <th className="py-1.5">Vence</th>
              <th className="py-1.5 text-right">Importe</th>
              <th className="py-1.5 text-right print:hidden">Boleta</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-borde">
            {d.cuotas.map((c) => (
              <tr key={c.id}>
                <td className="py-1">{c.numero}</td>
                <td className="py-1 whitespace-nowrap">
                  {fechaCalendario(c.vence_el)}
                  {c.vencida && <span className="ml-2 text-xs text-error">Atrasada</span>}
                </td>
                <td className="py-1 text-right whitespace-nowrap tabular-nums">{pesos(c.importe)}</td>
                <td className="py-1 text-right print:hidden">
                  {c.boleta ? (
                    <Link href={`/antenas/boletas/${c.boleta.id}`} className="text-marca-700 underline">
                      {c.pagada ? 'Pagada' : 'Ver boleta'}
                      <span className="sr-only"> de la cuota {c.numero}</span>
                    </Link>
                  ) : (
                    d.puede_emitir && (
                      <Accion
                        accion={emitirCuota}
                        ocultos={{ id: c.id }}
                        texto="Emitir"
                        accesible={`boleta de la cuota ${c.numero}`}
                        titulo={`Emitir la boleta de la cuota ${c.numero}`}
                        descripcion={
                          c.vencida
                            ? 'Está atrasada: la boleta suma el interés por mora hasta el nuevo vencimiento.'
                            : `Se puede pagar hasta el ${fechaCalendario(c.vence_el)}.`
                        }
                        textoConfirmar="Emitir boleta"
                      />
                    )
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-20 hidden grid-cols-2 gap-10 text-center print:grid">
          <p className="border-t border-black pt-1">Firma y aclaración del contribuyente</p>
          <p className="border-t border-black pt-1">Firma y sello</p>
        </div>
        <p className="mt-3 text-xs text-suave">Hecho por {d.creado_por}. No es un comprobante de pago.</p>
      </article>
    </div>
  );
}
