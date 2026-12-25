import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { claseAlerta, type InspeccionesApi } from '@/lib/habilitaciones';

import { accesoHabilitaciones, leer } from '../../habilitaciones/datos';
import { CAJA, Vacio } from '../../rentas/contribuyentes/Listas';
import { Problema } from '../../rentas/contribuyentes/Problema';

export const metadata: Metadata = { title: 'Inspecciones · Comercio' };

const RENGLON = 'flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0';

export default async function Inspecciones() {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const r = await leer<InspeccionesApi>('/api/v1/habilitaciones/inspecciones', 'No pudimos cargar las inspecciones.');
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const { esperan, hechas } = r.datos;
  return (
    <div className="space-y-5 text-sm">
      <section aria-labelledby="t-esperan" className={CAJA}>
        <h2 id="t-esperan" className="mb-3 text-base font-semibold">
          Esperan inspección ({esperan.length})
        </h2>
        {esperan.length === 0 ? (
          <Vacio>No hay ninguna.</Vacio>
        ) : (
          <ul className="divide-y divide-borde">
            {esperan.map((h) => (
              <li key={h.id} className={RENGLON}>
                <div className="min-w-0">
                  <Comercio id={h.id} nombre={h.nombre} />
                  <p className="text-suave">
                    {h.domicilio} · {h.rubro}
                  </p>
                </div>
                <div className="sm:text-right">
                  <p>{h.estado_etiqueta}</p>
                  {h.alerta_etiqueta && <p className={claseAlerta(h.alerta)}>{h.alerta_etiqueta}</p>}
                  {h.subsanar_hasta && <p className="text-suave">Tiene que corregir hasta el {fechaCalendario(h.subsanar_hasta)}</p>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="t-hechas" className={CAJA}>
        <h2 id="t-hechas" className="mb-3 text-base font-semibold">
          Hechas
        </h2>
        {hechas.length === 0 ? (
          <Vacio>Todavía no se registró ninguna.</Vacio>
        ) : (
          <ul className="divide-y divide-borde">
            {hechas.map((i) => (
              <li key={i.id} className={RENGLON}>
                <div className="min-w-0">
                  <Comercio id={i.habilitacion_id} nombre={i.nombre} />
                  <p className="text-suave">{i.domicilio}</p>
                  {i.observaciones && <p className="break-words whitespace-pre-line">{i.observaciones}</p>}
                </div>
                <div className="sm:text-right">
                  <p className={i.conforme ? 'font-medium' : 'font-medium text-error'}>
                    {i.conforme ? 'Conforme' : 'No conforme'}
                  </p>
                  <p className="text-suave">
                    {fechaCalendario(i.fecha)}, {i.inspector}
                  </p>
                  {i.tiene_acta && (
                    <a href={`/habilitaciones/actas/${i.id}`} className="text-marca-700 underline">
                      Acta<span className="sr-only"> de {i.nombre}</span>
                    </a>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

/** El resultado de una inspección se registra en la habilitación. */
function Comercio({ id, nombre }: { id: string; nombre: string }) {
  return (
    <Link href={`/habilitaciones/${id}`} prefetch={false} className="font-medium text-marca-700 underline">
      {nombre}
    </Link>
  );
}
