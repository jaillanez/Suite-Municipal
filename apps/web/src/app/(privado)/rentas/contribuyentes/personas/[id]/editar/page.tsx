import type { Metadata } from 'next';

import type { ListasApi } from '@/lib/rentas';

import { leer } from '../../../../datos';
import { FormContribuyente } from '../../../FormContribuyente';
import { NO_EDITA, Problema } from '../../../Problema';
import { leerPersona, nombreConocido } from '../datos';

export const metadata: Metadata = { title: 'Datos del contribuyente · Rentas' };

export default async function EditarContribuyente({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [[ficha, registro], listas] = await Promise.all([
    leerPersona(id),
    leer<ListasApi>('/api/v1/rentas/contribuyentes/listas', 'No pudimos abrir la carga.'),
  ]);
  if (!ficha.ok) return <Problema mensaje={ficha.mensaje} />;
  if (!registro.ok) return <Problema mensaje={registro.mensaje} />;
  if (!registro.datos.puede_editar) return <Problema mensaje={NO_EDITA} />;
  if (!listas.ok) return <Problema mensaje={listas.mensaje} />;
  const f = ficha.datos;
  const d = registro.datos.datos;
  // Lo que todavía no cargó Rentas se propone con lo que ya se sabe.
  const valor = d.version ? d : { ...d, celular: f.telefonos[0] ?? '', correo: f.correos[0] ?? '' };
  return (
    <FormContribuyente
      id={f.id}
      valor={valor}
      figura={d.version ? undefined : nombreConocido(f) || undefined}
      listas={listas.datos}
    />
  );
}
