import { CheckCircle2, XCircle } from 'lucide-react';
import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';

export const metadata: Metadata = { title: 'Verificar un inspector', robots: { index: false } };
export const dynamic = 'force-dynamic';

interface CredencialPublica {
  nombre: string;
  funcion: string;
  vence_en: string;
  tiene_foto: boolean;
}

/** Lo que abre el QR de la credencial del inspector. */
export default async function VerificarInspector({ params }: { params: Promise<{ codigo: string }> }) {
  const [municipio, { codigo }] = await Promise.all([datosMunicipio(), params]);
  let c: CredencialPublica | null = null;
  let noExiste = false;
  try {
    c = await llamarApi<CredencialPublica>(`/api/v1/publico/inspectores/${encodeURIComponent(codigo)}`, {}, false);
  } catch (e) {
    noExiste = e instanceof ErrorApi && (e.estado === 404 || e.estado === 422);
  }
  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900">Verificar un inspector</h1>
        {c ? (
          <section aria-labelledby="t-cred" className="mt-6 rounded-lg border border-borde bg-white p-5 text-center">
            <h2 id="t-cred" className="flex items-center justify-center gap-2 text-lg font-semibold">
              <CheckCircle2 aria-hidden className="size-6 text-exito" />
              Credencial vigente
            </h2>
            {c.tiene_foto && (
              // eslint-disable-next-line @next/next/no-img-element -- la sirve la API, no hay qué optimizar
              <img
                src={`/verificar-inspector/${encodeURIComponent(codigo)}/foto`}
                alt={`Foto de ${c.nombre}`}
                className="mx-auto mt-4 size-40 rounded-lg object-cover"
              />
            )}
            <p className="mt-4 text-xl font-semibold">{c.nombre}</p>
            <p>{c.funcion}</p>
            <p className="mt-2 text-sm text-suave">Vence el {fechaHora(c.vence_en)}</p>
          </section>
        ) : (
          <p role="alert" className="mt-6 flex items-start gap-2 rounded-md border border-borde bg-white p-4 text-error">
            <XCircle aria-hidden className="mt-0.5 size-5 shrink-0" />
            {noExiste
              ? 'Esta credencial no está vigente. Si alguien se presenta con ella, consultá en la Municipalidad.'
              : 'No pudimos verificar la credencial. Intentá de nuevo en unos minutos.'}
          </p>
        )}
      </main>
    </div>
  );
}
