import type { Metadata } from 'next';

import type { DatosInmuebleApi, FichaInmuebleApi, ListasApi, RegistroApi } from '@/lib/rentas';

import { leer } from '../../../datos';
import { FormInmueble } from '../../FormInmueble';
import { NO_EDITA, Problema } from '../../Problema';

export const metadata: Metadata = { title: 'Datos del inmueble · Rentas' };

export default async function EditarInmueble({ params }: { params: Promise<{ nomenclatura: string }> }) {
  const { nomenclatura } = await params;
  const url = `/api/v1/rentas/contribuyentes/inmuebles/${encodeURIComponent(nomenclatura)}`;
  const [ficha, registro, listas] = await Promise.all([
    leer<FichaInmuebleApi>(url, 'No pudimos cargar el inmueble.'),
    leer<RegistroApi<DatosInmuebleApi | null>>(`${url}/registro`, 'No pudimos cargar los datos del inmueble.'),
    leer<ListasApi>('/api/v1/rentas/contribuyentes/listas', 'No pudimos abrir la carga.'),
  ]);
  if (!ficha.ok) return <Problema mensaje={ficha.mensaje} />;
  if (!registro.ok) return <Problema mensaje={registro.mensaje} />;
  if (!registro.datos.puede_editar) return <Problema mensaje={NO_EDITA} />;
  if (!listas.ok) return <Problema mensaje={listas.mensaje} />;
  const { inmueble, planes } = ficha.datos;
  return (
    <FormInmueble
      nomenclatura={ficha.datos.nomenclatura}
      valor={registro.datos.datos}
      informe={{ domicilio: inmueble?.domicilio ?? planes[0]?.domicilio ?? '', barrio: inmueble?.barrio ?? '' }}
      listas={listas.datos}
    />
  );
}
