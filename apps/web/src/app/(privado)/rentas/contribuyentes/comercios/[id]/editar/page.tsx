import type { Metadata } from 'next';

import type { ListasApi, RegistroComercioApi } from '@/lib/rentas';

import { leer } from '../../../../datos';
import { FormComercio } from '../../../FormComercio';
import { NO_EDITA, Problema } from '../../../Problema';

export const metadata: Metadata = { title: 'Datos del comercio · Rentas' };

export default async function EditarComercio({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [registro, listas] = await Promise.all([
    leer<RegistroComercioApi>(
      `/api/v1/rentas/contribuyentes/comercios/${encodeURIComponent(id)}/registro`,
      'No pudimos cargar el comercio.',
    ),
    leer<ListasApi>('/api/v1/rentas/contribuyentes/listas', 'No pudimos abrir la carga.'),
  ]);
  if (!registro.ok) return <Problema mensaje={registro.mensaje} />;
  if (!registro.datos.puede_editar) return <Problema mensaje={NO_EDITA} />;
  if (!listas.ok) return <Problema mensaje={listas.mensaje} />;
  return <FormComercio valor={registro.datos.datos} porUnir={registro.datos.por_unir} listas={listas.datos} />;
}
