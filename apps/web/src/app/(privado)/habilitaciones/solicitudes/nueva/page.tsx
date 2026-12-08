import type { Metadata } from 'next';

import { FormularioSolicitud } from '@/components/habilitaciones/FormularioSolicitud';
import type { RequisitosHabilitacionApi } from '@/lib/habilitaciones';

import { accesoHabilitaciones, leer } from '../../datos';

export const metadata: Metadata = { title: 'Cargar solicitud · Habilitaciones' };

export default async function NuevaSolicitud() {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  if (!acceso.datos.opera) {
    return (
      <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
        Tu oficina consulta Habilitaciones: no puede cargar solicitudes.
      </p>
    );
  }
  const requisitos = await leer<RequisitosHabilitacionApi>(
    '/api/v1/publico/habilitaciones/requisitos',
    'No pudimos cargar el formulario.',
  );
  return (
    <div className="max-w-3xl space-y-4">
      <p className="text-sm text-suave">
        Para una solicitud que llegó en papel o por otro medio. Queda como «recibida» y al titular le llega por correo
        el número y el enlace para seguir el trámite.
      </p>
      {!requisitos.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {requisitos.mensaje}
        </p>
      ) : (
        <FormularioSolicitud requisitos={requisitos.datos} manual />
      )}
    </div>
  );
}
