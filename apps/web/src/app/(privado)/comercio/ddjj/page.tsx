import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO } from '@/lib/clases';
import { ESTADOS_BANDEJA } from '@/lib/declaraciones';
import { fechaCalendario } from '@/lib/fechas';

import { buscarDeclaraciones } from './acciones';
import { Bandeja } from './Bandeja';
import { inicioDdjj } from './datos';

export const metadata: Metadata = { title: 'DDJJ · Comercio' };

export default async function PaginaDdjj({
  searchParams,
}: {
  searchParams: Promise<{ anio?: string; estado?: string }>;
}) {
  const [consulta, inicio] = await Promise.all([searchParams, inicioDdjj()]);
  if (!inicio.ok) return <Aviso mensaje={inicio.mensaje} />;
  const { ejercicios } = inicio.datos;
  const ejercicio = ejercicios.find((e) => String(e.anio) === consulta.anio) ?? ejercicios[0];
  if (!ejercicio) return <Aviso mensaje="No hay ningún año cargado." />;
  const estado = ESTADOS_BANDEJA.some((e) => e.valor === consulta.estado) ? consulta.estado! : '';
  const bandeja = await buscarDeclaraciones(ejercicio.anio, estado, '');
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold">Declaraciones juradas {ejercicio.anio}</h2>
          <p className="text-sm text-suave">
            Vence el {fechaCalendario(ejercicio.vence_el)}. Por internet: {ejercicio.abierta ? 'abierta' : 'cerrada'}.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/comercio/ddjj/configuracion" className={`${CLASE_BOTON_SECUNDARIO} bg-white`}>
            Configuración
          </Link>
          <Link href={`/comercio/ddjj/nueva?anio=${ejercicio.anio}`} className={CLASE_BOTON_PRINCIPAL}>
            Cargar una en papel
          </Link>
        </div>
      </div>
      {bandeja.ok ? (
        <Bandeja
          key={`${ejercicio.anio}-${estado}`}
          anios={ejercicios.map((e) => e.anio)}
          anio={ejercicio.anio}
          estado={estado}
          inicial={bandeja.datos}
        />
      ) : (
        <Aviso mensaje={bandeja.mensaje} />
      )}
    </div>
  );
}

function Aviso({ mensaje }: { mensaje: string }) {
  return (
    <p role="alert" className="rounded-md border border-borde bg-white p-4 text-sm">
      {mensaje}
    </p>
  );
}
