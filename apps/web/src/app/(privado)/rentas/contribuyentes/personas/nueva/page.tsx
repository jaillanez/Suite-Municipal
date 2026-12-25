import type { Metadata } from 'next';

import type { ListasApi } from '@/lib/rentas';

import { accesoRentas, leer } from '../../../datos';
import { FormContribuyente } from '../../FormContribuyente';
import { NO_EDITA, Problema } from '../../Problema';

export const metadata: Metadata = { title: 'Nuevo contribuyente' };

export default async function NuevoContribuyente() {
  const acceso = await accesoRentas();
  if (!acceso.ok) return <Problema mensaje={acceso.mensaje} />;
  if (!acceso.datos.edita_contribuyentes) return <Problema mensaje={NO_EDITA} />;
  const listas = await leer<ListasApi>('/api/v1/rentas/contribuyentes/listas', 'No pudimos abrir la carga.');
  if (!listas.ok) return <Problema mensaje={listas.mensaje} />;
  return <FormContribuyente listas={listas.datos} />;
}
