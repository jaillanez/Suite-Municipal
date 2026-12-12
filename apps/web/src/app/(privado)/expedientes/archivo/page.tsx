import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { ExpedienteResumenApi } from '@/lib/expedientes';

import { accesoExpedientes, parametro, type Parametros } from '../datos';
import { ListaExpedientes } from '../Lista';

export const metadata: Metadata = { title: 'Archivo de expedientes' };

/** Expedientes archivados con hasta cuándo conservarlos. Solo informa: el sistema no borra nada. */
export default async function Archivo({ searchParams }: { searchParams: Promise<Parametros> }) {
  const [resultado, p] = await Promise.all([accesoExpedientes(), searchParams]);
  if (!resultado.ok || !(resultado.acceso.gestiona || resultado.acceso.consulta_todo)) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        Solo Mesa de Entradas puede ver el archivo completo.
      </p>
    );
  }
  const { acceso } = resultado;
  const cumplidos = parametro(p, 'cumplidos', 2) === 'si';
  let filas: ExpedienteResumenApi[] | null = null;
  let error: string | null = null;
  try {
    filas = await llamarApi<ExpedienteResumenApi[]>(`/api/v1/expedientes/archivo${cumplidos ? '?cumplidos=true' : ''}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el archivo.';
  }
  const filtro = (activo: boolean) =>
    `rounded-full border px-3 py-1 text-sm ${activo ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'}`;
  return (
    <div className="space-y-4">
      <p className="text-sm text-suave">
        Expedientes archivados, del más viejo al más nuevo, con hasta cuándo conservarlos según el plazo de su tipo de
        trámite (se carga en «Recorridos de trámites»). El sistema no borra nada: la lista sirve para decidir qué hacer
        con los que ya cumplieron el plazo.
      </p>
      <nav aria-label="Filtro del archivo" className="flex flex-wrap gap-2">
        <Link href="/expedientes/archivo" aria-current={!cumplidos ? 'page' : undefined} className={filtro(!cumplidos)}>
          Todos los archivados
        </Link>
        <Link
          href="/expedientes/archivo?cumplidos=si"
          aria-current={cumplidos ? 'page' : undefined}
          className={filtro(cumplidos)}
        >
          Cumplieron el plazo de conservación
        </Link>
      </nav>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : filas ? (
        <ListaExpedientes
          filas={filas.map((expediente) => ({ expediente }))}
          oficinas={acceso.oficinas}
          vacio={
            cumplidos ? 'Ningún expediente cumplió todavía su plazo de conservación.' : 'No hay expedientes archivados.'
          }
        />
      ) : null}
    </div>
  );
}
