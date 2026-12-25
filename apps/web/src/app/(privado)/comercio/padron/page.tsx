import type { Metadata } from 'next';

import { API_COMERCIO, type OpcionesPadronApi } from '@/lib/comercio';

import { accesoHabilitaciones, leer } from '../../habilitaciones/datos';
import { Problema } from '../../rentas/contribuyentes/Problema';
import { buscarPadron } from '../acciones';
import { ListaPadron } from './ListaPadron';

export const metadata: Metadata = { title: 'Padrón · Comercio' };

export default async function Padron() {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const [inicial, opciones] = await Promise.all([
    buscarPadron({}),
    leer<OpcionesPadronApi>(`${API_COMERCIO}/padron/opciones`, 'No pudimos cargar los filtros.'),
  ]);
  if (!inicial.ok) return <Problema mensaje={inicial.mensaje} />;
  if (!opciones.ok) return <Problema mensaje={opciones.mensaje} />;
  return <ListaPadron inicial={inicial.datos} opciones={opciones.datos} />;
}
