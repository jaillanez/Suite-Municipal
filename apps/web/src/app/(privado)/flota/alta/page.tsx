import type { Metadata } from 'next';

import type { OpcionesFlotaApi } from '@/lib/flota';

import { accesoFlota, leer } from '../datos';
import { FormularioAlta } from './FormularioAlta';

export const metadata: Metadata = { title: 'Alta de unidad · Flota' };

export default async function Alta() {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null;
  if (!acceso.datos.opera) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Las unidades las da de alta la oficina de Flota o un administrador.
      </p>
    );
  }
  const opciones = await leer<OpcionesFlotaApi>('/api/v1/flota/opciones', 'No pudimos cargar las opciones.');
  if (!opciones.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {opciones.mensaje}
      </p>
    );
  }
  return <FormularioAlta opciones={opciones.datos} />;
}
