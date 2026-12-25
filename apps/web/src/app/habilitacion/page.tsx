import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { FormularioSolicitud } from '@/components/habilitaciones/FormularioSolicitud';
import { ErrorApi, llamarApi } from '@/lib/api';
import { type RequisitosHabilitacionApi, codigoSolicitudAnterior } from '@/lib/habilitaciones';
import { datosMunicipio } from '@/lib/municipio';

export const metadata: Metadata = { title: 'Habilitación comercial' };
export const dynamic = 'force-dynamic';

export default async function SolicitudHabilitacion({
  searchParams,
}: {
  searchParams: Promise<{ codigo?: string | string[] }>;
}) {
  // En suite-tarjeta, «completar la documentación» era esta misma página con el código SOL-….
  const { codigo } = await searchParams;
  const anterior = typeof codigo === 'string' ? codigoSolicitudAnterior(codigo.slice(0, 30)) : null;
  if (anterior) redirect(`/habilitacion/seguimiento/${encodeURIComponent(anterior)}`);
  const municipio = await datosMunicipio();
  let requisitos: RequisitosHabilitacionApi | null = null;
  let error: string | null = null;
  try {
    requisitos = await llamarApi<RequisitosHabilitacionApi>('/api/v1/publico/habilitaciones/requisitos', {}, false);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el formulario. Intentá de nuevo en unos minutos.';
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900 sm:text-3xl">Solicitud de habilitación comercial</h1>
        <p className="mt-3 text-suave">
          Para abrir un comercio hace falta la habilitación municipal. Completá el formulario y adjuntá los papeles. No
          hace falta crear una cuenta: te enviamos por correo el número de solicitud y un enlace para seguir el trámite.
        </p>
        <p className="mt-2 text-sm">
          ¿Ya tenés una habilitación?{' '}
          <Link href="/verificar-habilitacion" className="text-marca-700 underline">
            Verificala con el código del certificado
          </Link>
          .
        </p>
        <div className="mt-6">
          {error ? (
            <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
              {error}{' '}
              <a href="/habilitacion" className="underline">
                Reintentar
              </a>
            </p>
          ) : requisitos ? (
            <FormularioSolicitud requisitos={requisitos} />
          ) : null}
        </div>
      </main>
    </div>
  );
}
