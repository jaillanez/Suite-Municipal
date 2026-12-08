import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import type { FilaPadronApi, OpcionesFlotaApi } from '@/lib/flota';
import { ETIQUETA_ESTADO_UNIDAD, ETIQUETA_SEMAFORO, type Semaforo } from '@/lib/flota';

import { accesoFlota, leer } from './datos';
import { TablaPadron } from './TablaPadron';

export const metadata: Metadata = { title: 'Flota' };

const FILTROS = ['q', 'sede', 'tipo', 'area', 'estado', 'semaforo'] as const;

export default async function Padron({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null; // el layout ya lo explica
  const sp = await searchParams;
  const params = new URLSearchParams();
  for (const f of FILTROS) {
    const v = (sp[f] ?? '').trim();
    if (v) params.set(f, v);
  }
  const [filas, opciones] = await Promise.all([
    leer<FilaPadronApi[]>(`/api/v1/flota/unidades?${params}`, 'No pudimos cargar el padrón.'),
    leer<OpcionesFlotaApi>('/api/v1/flota/opciones', 'No pudimos cargar las opciones.'),
  ]);
  const op = opciones.ok ? opciones.datos : null;
  const conteo = (s: Semaforo) => (filas.ok ? filas.datos.filter((f) => f.semaforo === s).length : 0);

  return (
    <div className="space-y-5">
      <form className="grid gap-3 rounded-lg border border-borde bg-white p-4 sm:grid-cols-3 lg:grid-cols-6" role="search">
        <div className="sm:col-span-3 lg:col-span-2">
          <label htmlFor="f-q" className="text-sm font-medium">
            Buscar por patente o código
          </label>
          <input id="f-q" name="q" defaultValue={sp.q ?? ''} placeholder="Ej.: AB 123 CD o FL-COR-CA-001" className={CLASE_CAMPO} />
        </div>
        <Filtro id="sede" etiqueta="Sede" valor={sp.sede} opciones={(op?.sedes ?? []).map((s) => [s, s])} />
        <Filtro id="tipo" etiqueta="Tipo" valor={sp.tipo} opciones={(op?.tipos ?? []).map((t) => [t.codigo, t.nombre])} />
        <Filtro id="area" etiqueta="Área" valor={sp.area} opciones={(op?.areas ?? []).map((a) => [a, a])} />
        <Filtro
          id="estado"
          etiqueta="Estado"
          valor={sp.estado}
          opciones={Object.entries(ETIQUETA_ESTADO_UNIDAD)}
        />
        <Filtro
          id="semaforo"
          etiqueta="Documentación"
          valor={sp.semaforo}
          opciones={Object.entries(ETIQUETA_SEMAFORO)}
        />
        <div className="flex items-end gap-2 sm:col-span-3 lg:col-span-5">
          <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
            Filtrar
          </button>
          <Link href="/flota" className="rounded-md border border-borde px-4 py-2 text-sm">
            Limpiar
          </Link>
        </div>
      </form>

      {filas.ok && (
        <p className="text-sm text-suave">
          {filas.datos.length} unidad(es). Documentación: {conteo('ROJO')} con vencidos o que no deben salir,{' '}
          {conteo('AMARILLO')} por vencer, {conteo('VERDE')} al día y {conteo('GRIS')} sin documentación cargada.
        </p>
      )}

      {!filas.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {filas.mensaje}
        </p>
      ) : filas.datos.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          {params.size
            ? 'Ninguna unidad coincide con los filtros.'
            : acceso.datos.opera
              ? 'Todavía no hay unidades. Cargalas desde «Alta de unidad» o importá la planilla patrimonial.'
              : 'Todavía no hay unidades cargadas.'}
        </p>
      ) : (
        <TablaPadron filas={filas.datos} />
      )}
    </div>
  );
}

function Filtro({
  id,
  etiqueta,
  valor,
  opciones,
}: {
  id: string;
  etiqueta: string;
  valor: string | undefined;
  opciones: [string, string][];
}) {
  return (
    <div>
      <label htmlFor={`f-${id}`} className="text-sm font-medium">
        {etiqueta}
      </label>
      <select id={`f-${id}`} name={id} defaultValue={valor ?? ''} className={CLASE_CAMPO}>
        <option value="">Todos</option>
        {opciones.map(([v, t]) => (
          <option key={v} value={v}>
            {t}
          </option>
        ))}
      </select>
    </div>
  );
}
