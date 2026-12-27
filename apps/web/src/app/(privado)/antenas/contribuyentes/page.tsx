import type { Metadata } from 'next';

import type { FilaTitularApi } from '@/lib/antenas';
import { llamarApi } from '@/lib/api';

import { accesoAntenas, ANTENAS } from '../datos';
import { ErrorDeCarga } from '../Partes';
import { FormTitular } from './FormTitular';
import { Titulares } from './Titulares';

export const metadata: Metadata = { title: 'Contribuyentes · Antenas' };

export default async function Contribuyentes() {
  const [acceso, titulares] = await Promise.all([
    accesoAntenas(),
    llamarApi<FilaTitularApi[]>(`${ANTENAS}/titulares/buscar`, { method: 'POST', body: '{}' }).catch(() => null),
  ]);
  if (!titulares) return <ErrorDeCarga mensaje="No pudimos cargar los contribuyentes. Recargá la página." />;
  return <Titulares inicial={titulares} boton={acceso.ok && acceso.datos.carga && <FormTitular />} />;
}
