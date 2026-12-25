import type { Metadata } from 'next';

import { hoySanJuan } from '@/lib/fechas';

import { inicioDdjj } from '../datos';
import { CargaEnPapel } from './CargaEnPapel';

export const metadata: Metadata = { title: 'Cargar DDJJ en papel · Comercio' };

export default async function NuevaEnPapel({ searchParams }: { searchParams: Promise<{ anio?: string }> }) {
  const [{ anio }, inicio] = await Promise.all([searchParams, inicioDdjj()]);
  const ejercicio = inicio.ok
    ? (inicio.datos.ejercicios.find((e) => String(e.anio) === anio) ?? inicio.datos.ejercicios[0])
    : undefined;
  if (!inicio.ok || !ejercicio) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-sm">
        {inicio.ok ? 'No hay ningún año cargado.' : inicio.mensaje}
      </p>
    );
  }
  return (
    <div className="max-w-3xl">
      <h2 className="font-semibold">Cargar una declaración en papel, {ejercicio.anio}</h2>
      <CargaEnPapel
        ejercicio={ejercicio}
        listas={inicio.datos.listas}
        maxMb={inicio.datos.archivo_max_mb}
        hoy={hoySanJuan()}
      />
    </div>
  );
}
