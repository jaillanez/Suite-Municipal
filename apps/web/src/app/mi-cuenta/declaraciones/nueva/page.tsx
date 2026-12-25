import type { Metadata } from 'next';

import type { ListasDdjjApi } from '@/lib/declaraciones';
import { fechaCalendario } from '@/lib/fechas';
import { leerPortal, miCuenta } from '@/lib/portal/api';

import { NoSePudo, Volver } from '../../Piezas';
import { PasoDatos } from '../PasoDatos';
import { Recorrido } from '../Recorrido';

export const metadata: Metadata = { title: 'Declaración jurada' };

export default async function NuevaDeclaracion({ searchParams }: { searchParams: Promise<{ anio?: string }> }) {
  const { anio } = await searchParams;
  const [cuenta, formulario] = await Promise.all([
    miCuenta(),
    leerPortal<{ listas: ListasDdjjApi }>('/declaraciones/formulario', '/mi-cuenta'),
  ]);
  if (!cuenta.ok) return <NoSePudo mensaje={cuenta.mensaje} />;
  if (!formulario.ok) return <NoSePudo mensaje={formulario.mensaje} />;
  const ejercicio = cuenta.datos.ejercicios.find((e) => String(e.anio) === anio);
  if (!ejercicio) return <NoSePudo mensaje="La presentación por internet de ese año no está abierta." />;
  return (
    <div className="mx-auto max-w-3xl">
      <div className="max-sm:hidden">
        <Volver href="/mi-cuenta?ver=declaracion" />
      </div>
      <h1 className="text-xl font-bold sm:mt-2 sm:text-2xl tracking-tight text-marca-900">
        Declaración jurada {ejercicio.anio}
      </h1>
      <p className="mt-1 text-sm text-suave">
        Vence el {fechaCalendario(ejercicio.vence_el)}. Cada paso queda guardado.
      </p>
      <Recorrido paso="comercio" />
      <PasoDatos
        parte="comercio"
        ejercicio={ejercicio}
        listas={formulario.datos.listas}
        atras="/mi-cuenta?ver=declaracion"
      />
    </div>
  );
}
