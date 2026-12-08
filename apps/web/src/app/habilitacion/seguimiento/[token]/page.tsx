import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { CompletarPapeles } from '@/components/habilitaciones/CompletarPapeles';
import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { claseEstado, type SeguimientoHabilitacionApi } from '@/lib/habilitaciones';
import { datosMunicipio } from '@/lib/municipio';

export const metadata: Metadata = { title: 'Seguimiento de la habilitación', referrer: 'no-referrer' };
export const dynamic = 'force-dynamic';

export default async function Seguimiento({ params }: { params: Promise<{ token: string }> }) {
  const [{ token }, municipio] = await Promise.all([params, datosMunicipio()]);
  let s: SeguimientoHabilitacionApi | null = null;
  let error: string | null = null;
  try {
    s = await llamarApi<SeguimientoHabilitacionApi>(
      `/api/v1/publico/habilitaciones/seguimiento/${encodeURIComponent(token)}`,
      {},
      false,
    );
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el trámite. Intentá de nuevo en unos minutos.';
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900">Tu solicitud de habilitación comercial</h1>
        {error || !s ? (
          <div role="alert" className="mt-6 rounded-md border border-borde bg-white p-4">
            <p className="text-error">{error}</p>
            <a href="/habilitacion" className="mt-3 inline-block text-sm text-marca-700 underline">
              Ir al formulario de solicitud
            </a>
          </div>
        ) : (
          <>
            <section aria-labelledby="t-estado" className="mt-6 rounded-lg border border-borde bg-white p-4 sm:p-5">
              <h2 id="t-estado" className="text-sm text-suave">
                Solicitud n.º {s.numero}
              </h2>
              <p className="mt-1">
                <span className={`inline-block rounded-full border px-3 py-0.5 text-sm font-medium ${claseEstado(s.estado)}`}>
                  {s.estado_etiqueta}
                </span>
              </p>
              <p className="mt-3 font-medium">{s.nombre}</p>
              <p className="text-sm text-suave">
                {s.domicilio} · {s.rubro}
              </p>
              {s.motivo && (
                <div className="mt-3 rounded-md bg-fondo p-3 text-sm">
                  <p className="font-medium">Mensaje del municipio</p>
                  <p className="mt-1 whitespace-pre-line">{s.motivo}</p>
                </div>
              )}
              <p className="mt-3 text-xs text-suave">
                Presentada el {fechaHora(s.presentada_en)}. Último cambio: {fechaHora(s.actualizado_en)}.
              </p>
            </section>

            {s.habilitacion && (
              <section aria-labelledby="t-hab" className="mt-6 rounded-lg border border-borde bg-white p-4 sm:p-5">
                <h2 id="t-hab" className="font-semibold">
                  Habilitación
                </h2>
                <p className="mt-2">
                  <span
                    className={`inline-block rounded-full border px-3 py-0.5 text-sm font-medium ${claseEstado(s.habilitacion.estado)}`}
                  >
                    {s.habilitacion.estado_etiqueta}
                  </span>
                  {s.habilitacion.vence_el && (
                    <span className="ml-2 text-sm">Vence el {fechaCalendario(s.habilitacion.vence_el)}</span>
                  )}
                </p>
                <p className="mt-2 text-sm">
                  Código: <span className="font-mono">{s.habilitacion.codigo}</span>
                </p>
              </section>
            )}

            {s.puede_completar ? (
              <section aria-labelledby="t-completar" className="mt-6">
                <h2 id="t-completar" className="text-lg font-semibold">
                  Adjuntá lo que te pidieron
                </h2>
                <p className="mb-4 mt-1 text-sm text-suave">
                  Elegí el papel que corresponde y adjuntá el archivo. Si un papel ya estaba presentado, el nuevo lo
                  reemplaza.
                </p>
                <CompletarPapeles token={token} documentos={s.documentos} maxMb={s.archivo_max_mb} />
              </section>
            ) : null}

            <section aria-labelledby="t-papeles" className="mt-6 rounded-lg border border-borde bg-white">
              <h2 id="t-papeles" className="border-b border-borde px-4 py-3 font-semibold">
                Papeles presentados
              </h2>
              {s.archivos.length === 0 ? (
                <p className="p-4 text-sm text-suave">Todavía no hay papeles presentados.</p>
              ) : (
                <ul className="divide-y divide-borde">
                  {s.archivos.map((a) => (
                    <li key={a} className="px-4 py-2 text-sm">
                      {a}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
