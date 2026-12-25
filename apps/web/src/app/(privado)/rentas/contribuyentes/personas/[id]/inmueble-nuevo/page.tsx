import type { Metadata } from 'next';

import type { ListasApi } from '@/lib/rentas';

import { accesoRentas, leer } from '../../../../datos';
import { FormInmueble } from '../../../FormInmueble';
import { NO_EDITA, Problema } from '../../../Problema';
import { leerPersona } from '../datos';

export const metadata: Metadata = { title: 'Nuevo inmueble' };

export default async function NuevoInmueble({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const acceso = await accesoRentas();
  if (!acceso.ok) return <Problema mensaje={acceso.mensaje} />;
  if (!acceso.datos.edita_inmuebles) return <Problema mensaje={NO_EDITA} />;
  const [[ficha], listas] = await Promise.all([
    leerPersona(id),
    leer<ListasApi>('/api/v1/rentas/contribuyentes/listas', 'No pudimos abrir la carga.'),
  ]);
  if (!ficha.ok) return <Problema mensaje={ficha.mensaje} />;
  if (!listas.ok) return <Problema mensaje={listas.mensaje} />;
  return <FormInmueble persona={{ id: ficha.datos.id, nombre: ficha.datos.nombre }} listas={listas.datos} />;
}
