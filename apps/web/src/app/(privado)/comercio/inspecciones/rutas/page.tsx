import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/lib/clases';
import { API_COMERCIO, type InspectorApi, type RutaFilaApi, fechaDeConsulta } from '@/lib/comercio';
import { sumarDias } from '@/lib/fechas';

import { accesoHabilitaciones, leer } from '../../../habilitaciones/datos';
import { CAJA, Vacio } from '../../../rentas/contribuyentes/Listas';
import { Problema } from '../../../rentas/contribuyentes/Problema';
import { FiltroFechas } from '../FiltroFechas';
import { ListaRutas } from '../ListaRutas';

export const metadata: Metadata = { title: 'Rutas de inspección · Comercio' };

export default async function Rutas({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { hoy, opera } = acceso.datos;
  const consulta = await searchParams;
  const desde = fechaDeConsulta(consulta.desde, sumarDias(hoy, -7));
  const hasta = fechaDeConsulta(consulta.hasta, sumarDias(hoy, 14));
  const inspectores = await leer<InspectorApi[]>(`${API_COMERCIO}/inspectores`, 'No pudimos cargar los inspectores.');
  const lista = inspectores.ok ? inspectores.datos : [];
  const inspector = lista.find((i) => i.id === consulta.inspector)?.id ?? '';
  const r = await leer<RutaFilaApi[]>(
    `${API_COMERCIO}/rutas?${new URLSearchParams({ desde, hasta, ...(inspector && { inspector_id: inspector }) })}`,
    'No pudimos cargar las rutas.',
  );
  return (
    <div className="space-y-5 text-sm">
      {opera && (
        <Link href="/comercio/inspecciones/rutas/nueva" className={`${CLASE_BOTON_PRINCIPAL} inline-block`}>
          Armar una ruta
        </Link>
      )}
      <FiltroFechas desde={desde} hasta={hasta}>
        <div className="col-span-2">
          <label htmlFor="r-inspector" className="text-sm font-medium">
            Inspector
          </label>
          <select id="r-inspector" name="inspector" defaultValue={inspector} className={CLASE_CAMPO}>
            <option value="">Todos</option>
            {lista.map((i) => (
              <option key={i.id} value={i.id}>
                {i.nombre}
              </option>
            ))}
          </select>
        </div>
      </FiltroFechas>
      {!r.ok ? (
        <Problema mensaje={r.mensaje} />
      ) : (
        <section aria-label="Rutas" className={CAJA}>
          {r.datos.length === 0 ? <Vacio>No hay rutas en esas fechas.</Vacio> : <ListaRutas rutas={r.datos} />}
        </section>
      )}
    </div>
  );
}
