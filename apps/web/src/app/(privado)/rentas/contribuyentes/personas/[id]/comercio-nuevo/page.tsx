import type { Metadata } from 'next';

import type { ListasApi } from '@/lib/rentas';

import { accesoRentas, leer } from '../../../../datos';
import { FormComercio } from '../../../FormComercio';
import { NO_EDITA, Problema } from '../../../Problema';
import { leerPersona } from '../datos';

export const metadata: Metadata = { title: 'Nuevo comercio' };

export default async function NuevoComercio({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const acceso = await accesoRentas();
  if (!acceso.ok) return <Problema mensaje={acceso.mensaje} />;
  if (!acceso.datos.edita_comercios) return <Problema mensaje={NO_EDITA} />;
  const [[ficha, registro], listas] = await Promise.all([
    leerPersona(id),
    leer<ListasApi>('/api/v1/rentas/contribuyentes/listas', 'No pudimos abrir la carga.'),
  ]);
  if (!ficha.ok) return <Problema mensaje={ficha.mensaje} />;
  if (!registro.ok) return <Problema mensaje={registro.mensaje} />;
  if (!listas.ok) return <Problema mensaje={listas.mensaje} />;
  return (
    <FormComercio
      persona={{ id: ficha.datos.id, nombre: ficha.datos.nombre }}
      porUnir={registro.datos.por_unir}
      listas={listas.datos}
    />
  );
}
