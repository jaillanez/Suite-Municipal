import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { FormularioInscripcion } from '@/components/proveedores/FormularioInscripcion';
import { DatosProveedor, EstadoProveedorEtiqueta, ListaArchivos } from '@/components/proveedores/Ficha';
import { ErrorApi, llamarApi, type RequisitosProveedorApi, type SeguimientoProveedorApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';

export const metadata: Metadata = { title: 'Seguimiento de la inscripción', referrer: 'no-referrer' };
export const dynamic = 'force-dynamic';

export default async function Seguimiento({ params }: { params: Promise<{ token: string }> }) {
  const [{ token }, municipio] = await Promise.all([params, datosMunicipio()]);
  let seguimiento: SeguimientoProveedorApi | null = null;
  let requisitos: RequisitosProveedorApi | null = null;
  let error: string | null = null;
  try {
    seguimiento = await llamarApi<SeguimientoProveedorApi>(
      `/api/v1/publico/proveedores/seguimiento/${encodeURIComponent(token)}`,
      {},
      false,
    );
    if (seguimiento.puede_corregir) {
      requisitos = await llamarApi<RequisitosProveedorApi>('/api/v1/publico/proveedores/requisitos', {}, false);
    }
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el trámite. Intentá de nuevo en unos minutos.';
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900">Tu inscripción como proveedor</h1>
        {error || !seguimiento ? (
          <div role="alert" className="mt-6 rounded-md border border-borde bg-white p-4">
            <p className="text-error">{error}</p>
            <a href="/proveedores" className="mt-3 inline-block text-sm text-marca-700 underline">
              Ir al formulario de inscripción
            </a>
          </div>
        ) : (
          <>
            <section aria-labelledby="t-estado" className="mt-6 rounded-lg border border-borde bg-white p-4 sm:p-5">
              <h2 id="t-estado" className="text-sm text-suave">
                Estado del trámite
              </h2>
              <p className="mt-1">
                <EstadoProveedorEtiqueta estado={seguimiento.estado} etiqueta={seguimiento.estado_etiqueta} />
              </p>
              {seguimiento.motivo && (
                <div className="mt-3 rounded-md bg-fondo p-3 text-sm">
                  <p className="font-medium">Mensaje del municipio</p>
                  <p className="mt-1 whitespace-pre-line">{seguimiento.motivo}</p>
                </div>
              )}
              <p className="mt-3 text-xs text-suave">
                Presentada el {fechaHora(seguimiento.presentada_en)}. Último cambio: {fechaHora(seguimiento.actualizado_en)}.
              </p>
            </section>

            {seguimiento.puede_corregir && requisitos ? (
              <section aria-labelledby="t-corregir" className="mt-6">
                <h2 id="t-corregir" className="text-lg font-semibold">
                  Corregí y volvé a presentar
                </h2>
                <p className="mb-4 mt-1 text-sm text-suave">
                  Revisá los datos, cambiá lo que te pidieron y adjuntá los papeles nuevos. Al enviar te llega un
                  enlace nuevo por correo y este deja de funcionar.
                </p>
                <FormularioInscripcion
                  requisitos={requisitos}
                  token={token}
                  inicial={seguimiento.datos}
                  rubrosIniciales={seguimiento.rubros.map((r) => r.id)}
                  presentados={seguimiento.archivos}
                />
              </section>
            ) : (
              <>
                <DatosProveedor datos={seguimiento.datos} rubros={seguimiento.rubros} />
                <section aria-labelledby="t-papeles" className="mt-6 rounded-lg border border-borde bg-white">
                  <h2 id="t-papeles" className="border-b border-borde px-4 py-3 font-semibold">
                    Papeles presentados
                  </h2>
                  <ListaArchivos archivos={seguimiento.archivos} />
                </section>
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
