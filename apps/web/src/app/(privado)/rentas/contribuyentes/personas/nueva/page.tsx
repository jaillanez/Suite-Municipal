import type { Metadata } from 'next';

import type { ListasApi } from '@/lib/rentas';

import { leer } from '../../../datos';
import { FormContribuyente } from '../../FormContribuyente';
import { Problema } from '../../Problema';

export const metadata: Metadata = { title: 'Nuevo contribuyente · Rentas' };

export default async function NuevoContribuyente() {
  const listas = await leer<ListasApi>('/api/v1/rentas/contribuyentes/listas', 'No pudimos abrir la carga.');
  if (!listas.ok) return <Problema mensaje={listas.mensaje} />;
  return <FormContribuyente listas={listas.datos} />;
}
