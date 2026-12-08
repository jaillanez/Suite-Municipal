import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaHora } from '@/lib/fechas';
import { ETIQUETA_SOLICITUD, claseEstado, type SolicitudFilaApi } from '@/lib/habilitaciones';

import { accesoHabilitaciones, leer } from '../datos';

export const metadata: Metadata = { title: 'Solicitudes · Habilitaciones' };

export default async function Solicitudes({ searchParams }: { searchParams: Promise<{ estado?: string; q?: string }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { estado = '', q = '' } = await searchParams;
  const valido = estado in ETIQUETA_SOLICITUD ? estado : '';
  const buscar = q.slice(0, 100);
  const parametros = new URLSearchParams();
  if (valido) parametros.set('estado', valido);
  if (buscar) parametros.set('q', buscar);
  const filas = await leer<SolicitudFilaApi[]>(
    `/api/v1/habilitaciones/solicitudes?${parametros.toString()}`,
    'No pudimos cargar las solicitudes.',
  );

  return (
    <div className="space-y-5">
      <p className="text-sm text-suave">
        Solicitudes que llegan desde el formulario público ({' '}
        <Link href="/habilitacion" className="underline">
          /habilitacion
        </Link>
        ) o que carga el área. Se revisan, se aprueban y, aprobadas, se emite la provisoria.
      </p>
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4" role="search">
        <div className="min-w-48 flex-1">
          <label htmlFor="s-q" className="text-sm font-medium">
            Buscar
          </label>
          <input
            id="s-q"
            name="q"
            defaultValue={buscar}
            maxLength={100}
            placeholder="Número, razón social, apellido o calle"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor="s-estado" className="text-sm font-medium">
            Estado
          </label>
          <select id="s-estado" name="estado" defaultValue={valido} className={CLASE_CAMPO}>
            <option value="">Todos</option>
            {Object.entries(ETIQUETA_SOLICITUD).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </div>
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
          {valido || buscar ? 'No hay solicitudes que coincidan.' : 'Todavía no llegó ninguna solicitud.'}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-borde bg-white">
          <table className="w-full text-sm">
            <thead className="bg-fondo text-left text-suave">
              <tr>
                <th className="px-3 py-2 font-medium">N.º</th>
                <th className="px-3 py-2 font-medium">Comercio</th>
                <th className="px-3 py-2 font-medium">Titular</th>
                <th className="px-3 py-2 font-medium">Estado</th>
                <th className="px-3 py-2 font-medium">Presentada</th>
                <th className="px-3 py-2 font-medium">La atiende</th>
              </tr>
            </thead>
            <tbody>
              {filas.datos.map((s) => (
                <tr key={s.id} className="border-t border-borde align-top">
                  <td className="px-3 py-2">
                    <Link href={`/habilitaciones/solicitudes/${s.id}`} className="font-medium text-marca-700 underline">
                      {s.numero}
                    </Link>
                  </td>
                  <td className="px-3 py-2">
                    {s.nombre}
                    <p className="text-xs text-suave">
                      {s.domicilio} · {s.rubro}
                      {s.origen === 'MANUAL' && ' · cargada por el área'}
                    </p>
                  </td>
                  <td className="px-3 py-2">{s.titular}</td>
                  <td className="px-3 py-2">
                    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${claseEstado(s.estado)}`}>
                      {s.estado_etiqueta}
                    </span>
                  </td>
                  <td className="px-3 py-2">{fechaHora(s.presentada_en)}</td>
                  <td className="px-3 py-2">{s.tomada_por || <span className="text-suave">Nadie</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
