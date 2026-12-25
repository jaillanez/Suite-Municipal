import type { Metadata } from 'next';

import { API_COMERCIO, type OpcionesPadronApi } from '@/lib/comercio';

import { accesoHabilitaciones, leer } from '../../habilitaciones/datos';
import { Problema } from '../../rentas/contribuyentes/Problema';
import { buscarPadron } from '../acciones';
import { ListaPadron } from './ListaPadron';

export const metadata: Metadata = { title: 'Padrón · Comercio' };

export default async function Padron({ searchParams }: { searchParams: Promise<{ ver?: string }> }) {
  const posibles = (await searchParams).ver === 'investigar';
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const [inicial, opciones] = await Promise.all([
    buscarPadron({ posibles }),
    leer<OpcionesPadronApi>(`${API_COMERCIO}/padron/opciones`, 'No pudimos cargar los filtros.'),
  ]);
  if (!inicial.ok) return <Problema mensaje={inicial.mensaje} />;
  if (!opciones.ok) return <Problema mensaje={opciones.mensaje} />;
  return <ListaPadron posibles={posibles} inicial={inicial.datos} opciones={opciones.datos} />;
}
