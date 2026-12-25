import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { claseAlerta, type InspeccionesApi } from '@/lib/habilitaciones';

import { accesoHabilitaciones, leer } from '../../habilitaciones/datos';
import { CAJA, Vacio } from '../../rentas/contribuyentes/Listas';
import { Pestanas, elegida } from '../../rentas/contribuyentes/Pestanas';
import { Problema } from '../../rentas/contribuyentes/Problema';
import { PorPaginas } from '@/components/PorPaginas';

export const metadata: Metadata = { title: 'Inspecciones · Comercio' };

const RENGLON = 'flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0';

export default async function Inspecciones({ searchParams }: { searchParams: Promise<{ ver?: string | string[] }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const r = await leer<InspeccionesApi>('/api/v1/habilitaciones/inspecciones', 'No pudimos cargar las inspecciones.');
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const { esperan, hechas } = r.datos;
  const pestanas = [
    { clave: 'esperan', titulo: 'Esperan inspección', cantidad: esperan.length },
    { clave: 'hechas', titulo: 'Hechas', cantidad: hechas.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);
  return (
    <div className="space-y-5 text-sm">
      <Pestanas base="/comercio/inspecciones" pestanas={pestanas} actual={ver} nombre="Estado de las inspecciones" />

      {ver === 'esperan' && (
        <section aria-label="Esperan inspección" className={CAJA}>
          {esperan.length === 0 ? (
            <Vacio>No hay ninguna.</Vacio>
          ) : (
            <PorPaginas
              className="divide-y divide-borde"
              renglones={esperan.map((h) => (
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
            />
          )}
        </section>
      )}

      {ver === 'hechas' && (
        <section aria-label="Hechas" className={CAJA}>
          {hechas.length === 0 ? (
            <Vacio>Todavía no se registró ninguna.</Vacio>
          ) : (
            <PorPaginas
              className="divide-y divide-borde"
              renglones={hechas.map((i) => (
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
            />
          )}
        </section>
      )}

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
