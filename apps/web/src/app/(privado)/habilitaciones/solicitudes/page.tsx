import type { Metadata } from 'next';
import Link from 'next/link';

import { ETIQUETA_SOLICITUD } from '@/lib/habilitaciones';

import { buscarSolicitudes } from '../acciones';
import { accesoHabilitaciones } from '../datos';
import { ListaSolicitudes } from './ListaSolicitudes';

export const metadata: Metadata = { title: 'Solicitudes · Habilitaciones' };

export default async function Solicitudes({
  searchParams,
}: {
  searchParams: Promise<{ estado?: string | string[]; abiertas?: string }>;
}) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const consulta = await searchParams;
  const estado =
    typeof consulta.estado === 'string' && consulta.estado in ETIQUETA_SOLICITUD
      ? consulta.estado
      : consulta.abiertas === '1'
        ? 'ABIERTAS'
        : '';
  const filas = await buscarSolicitudes({ estado: estado === 'ABIERTAS' ? null : estado || null, q: '', mias: false });

  return (
    <div className="space-y-5">
      <p className="text-sm text-suave">
        Solicitudes que llegan desde el formulario público ({' '}
        <Link href="/habilitacion" className="underline">
          /habilitacion
        </Link>
        ) o que carga el área. Se revisan, se aprueban y, aprobadas, se emite la provisoria.
      </p>
      {!filas.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {filas.mensaje}
        </p>
      ) : (
        <ListaSolicitudes key={estado} inicial={filas.datos} estadoInicial={estado} opera={acceso.datos.opera} />
      )}
    </div>
  );
}
