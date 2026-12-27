import type { Metadata } from 'next';

import { type FilaTitularApi, type ListaAntenasApi, type PanelAntenasApi, verElegido } from '@/lib/antenas';
import { llamarApi } from '@/lib/api';
import { pesos } from '@/lib/presupuesto';

import { ANTENAS, leer } from './datos';
import { FormAntena } from './FormAntena';
import { Lista } from './Lista';
import { ErrorDeCarga } from './Partes';
import { Planilla } from './Planilla';

export const metadata: Metadata = { title: 'Antenas' };

export default async function Antenas({ searchParams }: { searchParams: Promise<Record<string, string | string[]>> }) {
  const p = await searchParams;
  const pagina = Math.max(1, Math.min(9999, Number(p.pagina) || 1));
  const filtros = { q: '', ver: verElegido(p.ver), pagina };
  const [panel, lista, titulares] = await Promise.all([
    leer<PanelAntenasApi>(`${ANTENAS}/panel`, 'No pudimos cargar Antenas.'),
    llamarApi<ListaAntenasApi>(`${ANTENAS}/buscar`, {
      method: 'POST',
      body: JSON.stringify(filtros),
    }).catch(() => null),
    llamarApi<FilaTitularApi[]>(`${ANTENAS}/titulares/buscar`, {
      method: 'POST',
      body: '{}',
    }).catch(() => []),
  ]);
  if (!panel.ok) return <ErrorDeCarga mensaje={panel.mensaje} />;
  if (!lista) return <ErrorDeCarga mensaje="No pudimos cargar las antenas. Recargá la página." />;
  const { acceso, cantidades, deuda_vencida, cobrado, planes_atrasados } = panel.datos;
  return (
    <div className="space-y-4">
      {acceso.falta_oficina && (
        <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Elegí la oficina en Rentas, Configuración.
        </p>
      )}
      <dl className="grid grid-cols-2 gap-3 text-sm lg:grid-cols-4">
        {[
          ['Antenas activas', String(cantidades.activas)],
          ['Deuda vencida a hoy', pesos(deuda_vencida)],
          ['Cobrado este año', pesos(cobrado)],
          ['Planes con cuotas atrasadas', String(planes_atrasados)],
        ].map(([titulo, valor], i) => (
          <div
            key={titulo}
            className={`${i > 1 ? 'max-sm:hidden ' : ''}rounded-md border border-borde bg-white px-3 py-2`}
          >
            <dt className="text-xs text-suave">{titulo}</dt>
            <dd className="text-base font-semibold tabular-nums sm:text-lg">{valor}</dd>
          </div>
        ))}
      </dl>
      <Lista
        key={filtros.ver}
        filtros={filtros}
        inicial={lista}
        cantidades={cantidades}
        botones={
          <>
            {acceso.carga && <FormAntena titulares={titulares} puedeExistentes={acceso.carga_existentes} />}
            {acceso.carga_existentes && <Planilla />}
          </>
        }
      />
    </div>
  );
}
