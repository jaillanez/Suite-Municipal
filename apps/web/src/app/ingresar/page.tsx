import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { mensajeAviso } from '@/lib/avisos';
import { config } from '@/lib/config';
import { NOMBRE_SISTEMA } from '@/lib/marca';
import { datosMunicipio } from '@/lib/municipio';
import { rutaInternaSegura } from '@/lib/sesion';

import { FormularioIngreso } from './FormularioIngreso';

export const metadata: Metadata = { title: 'Ingresar' };
export const dynamic = 'force-dynamic';

export default async function Ingresar({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [municipio, parametros] = await Promise.all([datosMunicipio(), searchParams]);
  const aviso = mensajeAviso(parametros.aviso);
  const volver = rutaInternaSegura(parametros.volver);

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-md flex-1 px-4 py-10">
        <div className="rounded-lg border border-borde bg-white p-6 shadow-sm">
          <h1 className="text-2xl font-semibold text-marca-900">Ingresar a {NOMBRE_SISTEMA.split(' — ')[0]}</h1>
          <p className="mt-2 text-sm text-suave">
            Usá tu <strong>DNI</strong> y la <strong>misma contraseña de Riva+</strong>. Es un solo usuario para los
            dos sistemas.
          </p>
          {aviso && (
            <p role="status" className="mt-4 rounded-md border border-marca-100 bg-marca-50 px-3 py-2 text-sm">
              {aviso}
            </p>
          )}
          <FormularioIngreso volver={volver} recuperarUrl={config.recuperarUrl} />
        </div>
      </main>
    </div>
  );
}
