import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaCalendario } from '@/lib/fechas';
import { ETIQUETA_HABILITACION, claseAlerta, claseEstado, type HabilitacionFilaApi } from '@/lib/habilitaciones';

import { PorPaginas } from '@/components/PorPaginas';
import { accesoHabilitaciones, leer } from './datos';

export const metadata: Metadata = { title: 'Habilitaciones' };

export default async function Bandeja({
  searchParams,
}: {
  searchParams: Promise<{ estado?: string; q?: string; todas?: string }>;
}) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { estado = '', q = '', todas = '' } = await searchParams;
  const valido = estado in ETIQUETA_HABILITACION ? estado : '';
  const buscar = q.slice(0, 100);
  const verTodas = todas === '1';
  const parametros = new URLSearchParams();
  if (valido) parametros.set('estado', valido);
  if (buscar) parametros.set('q', buscar);
  if (verTodas) parametros.set('todas', 'true');
  const filas = await leer<HabilitacionFilaApi[]>(
    `/api/v1/habilitaciones?${parametros.toString()}`,
    'No pudimos cargar las habilitaciones.',
  );
  const filtrado = Boolean(valido || buscar || verTodas);

  return (
    <div className="space-y-5">
      <p className="text-sm text-suave">
        {filtrado
          ? 'Habilitaciones que coinciden con la búsqueda.'
          : 'Lo que hay que atender: vencidas, por vencer, sin inspección o listas para la definitiva. Para ver todas, usá «Ver todas».'}
      </p>
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4" role="search">
        <div className="min-w-48 flex-1">
          <label htmlFor="h-q" className="text-sm font-medium">
            Buscar
          </label>
          <input
            id="h-q"
            name="q"
            defaultValue={buscar}
            maxLength={100}
            placeholder="Nombre, domicilio, rubro o código"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor="h-estado" className="text-sm font-medium">
            Estado
          </label>
          <select id="h-estado" name="estado" defaultValue={valido} className={CLASE_CAMPO}>
            <option value="">Todos</option>
            {Object.entries(ETIQUETA_HABILITACION).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </div>
        <label className="flex items-center gap-2 pb-2 text-sm">
          <input type="checkbox" name="todas" value="1" defaultChecked={verTodas} />
          Ver todas
        </label>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Filtrar
        </button>
      </form>

      {!filas.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {filas.mensaje}
        </p>
      ) : filas.datos.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          {filtrado
            ? 'No hay habilitaciones que coincidan.'
            : 'No hay nada pendiente. Las habilitaciones nuevas salen de una solicitud aprobada (pestaña «Solicitudes»).'}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-borde bg-white pb-3 [&_nav]:px-3">
          <PorPaginas
            key={parametros.toString()}
            className="w-full text-sm"
            encabezado={
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">Comercio</th>
                  <th className="px-3 py-2 font-medium">Estado</th>
                  <th className="hidden px-3 py-2 font-medium sm:table-cell">Vence</th>
                  <th className="hidden px-3 py-2 font-medium sm:table-cell">Qué hacer</th>
                </tr>
              </thead>
            }
            renglones={filas.datos.map((h) => (
                <tr key={h.id} className="border-t border-borde align-top">
                  <td className="px-3 py-2">
                    <Link href={`/habilitaciones/${h.id}`} className="font-medium text-marca-700 underline">
                      {h.nombre}
                    </Link>
                    <p className="text-xs text-suave">
                      {h.domicilio} · {h.rubro} · <span className="font-mono">{h.codigo}</span>
                    </p>
                    <span className="block text-xs sm:hidden">
                      {h.vence_el ? `Vence ${fechaCalendario(h.vence_el)}` : 'No vence'}
                      {h.alerta_etiqueta && <span className={claseAlerta(h.alerta)}> · {h.alerta_etiqueta}</span>}
                    </span>
                  </td>
                  <td className="px-3 py-2">
                    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${claseEstado(h.estado)}`}>
                      {h.estado_etiqueta}
                    </span>
                  </td>
                  <td className="hidden px-3 py-2 sm:table-cell">{h.vence_el ? fechaCalendario(h.vence_el) : 'No vence'}</td>
                  <td className={`hidden px-3 py-2 sm:table-cell ${claseAlerta(h.alerta)}`}>{h.alerta_etiqueta ?? '—'}</td>
                </tr>
              ))}
          />
        </div>
      )}
    </div>
  );
}
