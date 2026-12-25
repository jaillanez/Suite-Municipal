import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import type { ListasDdjjApi, MiDeclaracionApi } from '@/lib/declaraciones';
import { leerPortal } from '@/lib/portal/api';

import { NoSePudo, Volver } from '../../../Piezas';
import { FormularioDatos } from '../../FormularioDatos';

export const metadata: Metadata = { title: 'Cambiar los datos' };

export default async function CambiarDatos({ params }: { params: Promise<{ id: string }> }) {
  const id = encodeURIComponent((await params).id);
  const aca = `/mi-cuenta/declaraciones/${id}`;
  const [d, formulario] = await Promise.all([
    leerPortal<MiDeclaracionApi>(`/declaraciones/${id}`, `${aca}/datos`),
    leerPortal<{ listas: ListasDdjjApi }>('/declaraciones/formulario', `${aca}/datos`),
  ]);
  if (!d.ok) return <NoSePudo mensaje={d.mensaje} />;
  if (!formulario.ok) return <NoSePudo mensaje={formulario.mensaje} />;
  if (!d.datos.se_corrige) redirect(aca);
  return (
    <div className="mx-auto max-w-3xl">
      <Volver href={aca} texto="Declaración" />
      <h1 className="mt-3 text-2xl font-bold tracking-tight text-marca-900">
        Declaración jurada {d.datos.ejercicio.anio}
      </h1>
      <FormularioDatos
        id={id}
        ejercicio={d.datos.ejercicio}
        listas={formulario.datos.listas}
        valores={d.datos.declaracion.datos}
      />
    </div>
  );
}
