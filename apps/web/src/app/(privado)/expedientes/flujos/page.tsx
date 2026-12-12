import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import { nombreOficina, type FlujoConfigApi } from '@/lib/expedientes';

import { accesoExpedientes } from '../datos';
import { EditarConservacion, EditarPlazo } from './Plazo';

export const metadata: Metadata = { title: 'Recorridos de trámites' };

/** Tipos de trámite con su recorrido de oficinas y lo que pide cada paso para dar el pase. Solo
 * consulta: el editor de fichas para armarlos y cambiarlos llega en la próxima etapa. */
export default async function Flujos() {
  const resultado = await accesoExpedientes();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  let flujos: FlujoConfigApi[] = [];
  let sinTipo: number | null = null;
  let error: string | null = null;
  try {
    [flujos, { sin_tipo_anios: sinTipo }] = await Promise.all([
      llamarApi<FlujoConfigApi[]>('/api/v1/expedientes-config/flujos'),
      llamarApi<{ sin_tipo_anios: number | null }>('/api/v1/expedientes-config/conservacion'),
    ]);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los recorridos.';
  }
  if (error) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {error}
      </p>
    );
  }
  const of = (codigo: string | null) => (codigo ? nombreOficina(acceso.oficinas, codigo) : 'Oficina que inicia');
  return (
    <div className="space-y-6">
      <p className="text-sm text-suave">
        Cada tipo de trámite tiene un recorrido de oficinas. El pase va a la oficina que sigue y no sale si falta algo
        de lo que pide el paso; para volver atrás se usa «Devolver». Los expedientes sin tipo siguen con el pase libre.
        Cada paso puede tener un plazo en días hábiles: si se pasa, el expediente se marca «Plazo vencido» en la bandeja
        y en el inicio.
      </p>
      {flujos.length === 0 && (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          Todavía no hay tipos de trámite.
        </p>
      )}
      {flujos.map((f) => (
        <section
          key={f.tipo.codigo}
          aria-labelledby={`t-${f.tipo.codigo}`}
          className="rounded-lg border border-borde bg-white p-4"
        >
          <h2 id={`t-${f.tipo.codigo}`} className="font-semibold">
            {f.tipo.nombre}
            {!f.tipo.activo && <span className="ml-2 text-sm font-normal text-suave">(inactivo)</span>}
            <span className="ml-2 text-sm font-normal text-suave">versión {f.version}</span>
          </h2>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-suave">
            <span>{textoAnios(f.tipo.conservacion_anios ?? null)}</span>
            {acceso.gestiona && (
              <EditarConservacion tipo={f.tipo.codigo} nombre={f.tipo.nombre} anios={f.tipo.conservacion_anios ?? null} />
            )}
          </div>
          <ol className="mt-3 space-y-2">
            {f.pasos.map((p) => (
              <li key={p.orden} className="flex gap-3 rounded-md border border-borde p-3">
                <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-marca-50 text-xs font-semibold text-marca-700">
                  {p.orden}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {of(p.oficina)} <span className="font-normal text-suave">· {p.tarea}</span>
                  </p>
                  {p.requisitos.length > 0 ? (
                    <p className="text-sm text-suave">Para pasar: {p.requisitos.join('; ')}.</p>
                  ) : (
                    <p className="text-sm text-suave">Sin requisitos para pasar.</p>
                  )}
                  <p className="text-sm text-suave">
                    {p.plazo_dias === null
                      ? 'Sin plazo.'
                      : `Plazo: ${p.plazo_dias} ${p.plazo_dias === 1 ? 'día hábil' : 'días hábiles'}.`}
                  </p>
                </div>
                {acceso.gestiona && (
                  <div className="shrink-0 self-center">
                    <EditarPlazo flujo={f.id} orden={p.orden} oficina={of(p.oficina)} plazo={p.plazo_dias} />
                  </div>
                )}
              </li>
            ))}
          </ol>
        </section>
      ))}
      <section aria-labelledby="t-sin-tipo" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-sin-tipo" className="font-semibold">
          Expedientes sin tipo
        </h2>
        <p className="mt-1 text-sm text-suave">Pase libre, sin recorrido.</p>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-suave">
          <span>{textoAnios(sinTipo)}</span>
          {acceso.gestiona && <EditarConservacion tipo="" nombre="expedientes sin tipo" anios={sinTipo} />}
        </div>
      </section>
    </div>
  );
}

function textoAnios(anios: number | null) {
  return anios === null
    ? 'Plazo de conservación: sin definir.'
    : `Se conserva ${anios} ${anios === 1 ? 'año' : 'años'} después de archivado.`;
}
