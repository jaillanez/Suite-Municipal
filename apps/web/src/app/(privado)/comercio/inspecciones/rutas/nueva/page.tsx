import type { Metadata } from 'next';

import { API_COMERCIO, type InspectorApi, type OpcionesPadronApi } from '@/lib/comercio';

import { accesoHabilitaciones, leer } from '../../../../habilitaciones/datos';
import { Problema } from '../../../../rentas/contribuyentes/Problema';
import { leerCandidatas } from '../../../acciones';
import { ArmarRuta } from './ArmarRuta';

export const metadata: Metadata = { title: 'Armar una ruta · Comercio' };

export default async function NuevaRuta() {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  if (!acceso.datos.opera) return <Problema mensaje="Las rutas las arma la oficina de Comercio." />;
  const [candidatas, inspectores, opciones] = await Promise.all([
    leerCandidatas(),
    leer<InspectorApi[]>(`${API_COMERCIO}/inspectores`, 'No pudimos cargar los inspectores.'),
    leer<OpcionesPadronApi>(`${API_COMERCIO}/padron/opciones`, 'No pudimos cargar los rubros.'),
  ]);
  if (!candidatas.ok) return <Problema mensaje={candidatas.mensaje} />;
  if (!inspectores.ok) return <Problema mensaje={inspectores.mensaje} />;
  if (!opciones.ok) return <Problema mensaje={opciones.mensaje} />;
  return (
    <ArmarRuta
      hoy={acceso.datos.hoy}
      candidatas={candidatas.datos}
      inspectores={inspectores.datos.filter((i) => i.activo && i.email)}
      opciones={opciones.datos}
    />
  );
}
