import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { FormularioInscripcion } from '@/components/proveedores/FormularioInscripcion';
import { ErrorApi, llamarApi, type RequisitosProveedorApi } from '@/lib/api';
import { datosMunicipio } from '@/lib/municipio';

export const metadata: Metadata = { title: 'Inscripción de proveedores' };
export const dynamic = 'force-dynamic';

export default async function InscripcionProveedores() {
  const municipio = await datosMunicipio();
  let requisitos: RequisitosProveedorApi | null = null;
  let error: string | null = null;
  try {
    requisitos = await llamarApi<RequisitosProveedorApi>('/api/v1/publico/proveedores/requisitos', {}, false);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el formulario. Intentá de nuevo en unos minutos.';
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900 sm:text-3xl">Inscripción en el registro de proveedores</h1>
        <p className="mt-3 text-suave">
          Para venderle al municipio o ser invitado a cotizar, tu empresa o actividad tiene que estar inscripta en el
          registro de proveedores. Completá el formulario y adjuntá los papeles. No hace falta crear una cuenta: te
          enviamos por correo un enlace para seguir el trámite y corregir lo que te pidamos.
        </p>

        <div className="mt-6">
          {error ? (
            <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
              {error}{' '}
              <a href="/proveedores" className="underline">
                Reintentar
              </a>
            </p>
          ) : requisitos && requisitos.rubros.length === 0 ? (
            <p role="status" className="rounded-md border border-borde bg-white p-4">
              La inscripción todavía no está abierta: el municipio está terminando de cargar los rubros. Volvé a
              intentar más adelante.
            </p>
          ) : requisitos ? (
            <FormularioInscripcion requisitos={requisitos} />
          ) : null}
        </div>
      </main>
    </div>
  );
}
