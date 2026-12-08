import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { ErrorApi, llamarApi } from '@/lib/api';
import type { FichaPublicaApi } from '@/lib/flota';
import { datosMunicipio } from '@/lib/municipio';

export const metadata: Metadata = { title: 'Vehículo municipal', referrer: 'no-referrer', robots: { index: false } };
export const dynamic = 'force-dynamic';

/** Lo que se ve al escanear el QR pegado en un vehículo del municipio. */
export default async function VehiculoPublico({ params }: { params: Promise<{ codigo: string }> }) {
  const [{ codigo }, municipio] = await Promise.all([params, datosMunicipio()]);
  let ficha: FichaPublicaApi | null = null;
  let error = '';
  try {
    ficha = await llamarApi<FichaPublicaApi>(`/api/v1/publico/flota/${encodeURIComponent(codigo)}`, {}, false);
  } catch (e) {
    error =
      e instanceof ErrorApi && e.estado === 404
        ? 'Este código no corresponde a ningún vehículo del municipio.'
        : 'No pudimos cargar los datos. Intentá de nuevo en unos minutos.';
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-md flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900">Vehículo municipal</h1>
        {!ficha ? (
          <p role="alert" className="mt-6 rounded-md border border-borde bg-white p-4 text-error">
            {error}
          </p>
        ) : (
          <div className="mt-6 rounded-lg border border-borde bg-white p-5">
            <p className="text-3xl font-semibold tracking-wide">{ficha.dominio_visible || 'Sin patente'}</p>
            {ficha.codigo && <p className="mt-1 font-mono text-sm">{ficha.codigo}</p>}
            <dl className="mt-4 space-y-2 text-sm">
              {ficha.tipo_nombre && (
                <div>
                  <dt className="text-suave">Tipo</dt>
                  <dd>{ficha.tipo_nombre}</dd>
                </div>
              )}
              {ficha.sede && (
                <div>
                  <dt className="text-suave">Sede</dt>
                  <dd>{ficha.sede}</dd>
                </div>
              )}
            </dl>
            {ficha.telefono_contacto ? (
              <p className="mt-5 rounded-md bg-fondo p-3 text-sm">
                ¿Viste un problema con este vehículo? Avisá a Flota al{' '}
                <a href={`tel:${ficha.telefono_contacto.replace(/[^0-9+]/g, '')}`} className="font-medium underline">
                  {ficha.telefono_contacto}
                </a>
                .
              </p>
            ) : null}
          </div>
        )}
      </main>
    </div>
  );
}
