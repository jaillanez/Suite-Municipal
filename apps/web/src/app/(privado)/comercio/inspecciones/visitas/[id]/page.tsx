import type { Metadata } from 'next';
import Link from 'next/link';

import { API_COMERCIO, CARDINALES, type VisitaApi } from '@/lib/comercio';
import { fechaHora } from '@/lib/fechas';
import { VistaPrevia } from '@/components/VistaPrevia';

import { accesoHabilitaciones, leer } from '../../../../habilitaciones/datos';
import { CAJA, Vacio } from '../../../../rentas/contribuyentes/Listas';
import { Problema } from '../../../../rentas/contribuyentes/Problema';

export const metadata: Metadata = { title: 'Visita · Comercio' };

const RESPUESTA: Record<string, string> = {
  cumple: 'Cumple',
  no_cumple: 'No cumple',
  no_corresponde: 'No corresponde',
};
const FOTO: Record<string, string> = { fachada: 'Fachada', boleta: 'Boleta', firma: 'Firma' };

export default async function VerVisita({ params }: { params: Promise<{ id: string }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const r = await leer<VisitaApi>(`${API_COMERCIO}/visitas/${encodeURIComponent(id)}`, 'No pudimos cargar la visita.');
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const v = r.datos;
  const { identidad = {}, domicilio = {}, control = [] } = v.datos;
  const cardinal = domicilio.cardinal && domicilio.cardinal !== 'SIN' ? (CARDINALES[domicilio.cardinal] ?? domicilio.cardinal) : '';
  const nombre = identidad.nombre_fantasia || identidad.razon_social || 'Comercio sin nombre';
  const datos: [string, string | undefined][] = [
    ['Razón social', identidad.razon_social],
    ['Nombre de fantasía', identidad.nombre_fantasia],
    ['Propietario', identidad.titular],
    ['DNI del propietario', identidad.dni_propietario],
    ['Domicilio', [domicilio.calle, domicilio.numero, cardinal].filter(Boolean).join(' ')],
    ['Nomenclatura', domicilio.nomenclatura_catastral],
    ['Inscripción', v.inscripcion || 'No está inscripto'],
    ['Ubicación', v.lat === null || v.lon === null ? '' : `${v.lat}, ${v.lon}`],
  ];
  return (
    <div className="space-y-5 text-sm">
      <section className={CAJA}>
        <h2 className="text-xl font-semibold">
          {v.padron_id ? (
            <Link href={`/comercio/padron/${v.padron_id}`} prefetch={false} className="text-marca-700 underline">
              {nombre}
            </Link>
          ) : (
            nombre
          )}
        </h2>
        <p className="text-suave">
          Visita de {v.inspector}, {fechaHora(v.fecha)}
          {new Date(v.recibida_en).getTime() - new Date(v.fecha).getTime() > 3_600_000 && ` (llegó el ${fechaHora(v.recibida_en)})`}
        </p>
        <dl className="mt-4 grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-4">
          {datos.map(([etiqueta, valor]) => (
            <div key={etiqueta}>
              <dt className="text-suave">{etiqueta}</dt>
              <dd className="break-words">{valor || '—'}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section aria-labelledby="t-control" className={CAJA}>
        <h3 id="t-control" className="mb-2 text-base font-semibold">
          Qué se controló
        </h3>
        {control.length === 0 ? (
          <Vacio>No se respondió ningún control.</Vacio>
        ) : (
          <ul className="divide-y divide-borde">
            {control.map((c, i) => (
              <li key={i} className="flex flex-wrap justify-between gap-3 py-2">
                <span>
                  {c.texto || 'Control que ya no existe'}
                  {c.nota && <span className="block text-suave">{c.nota}</span>}
                </span>
                <span className={c.respuesta === 'no_cumple' ? 'font-medium text-error' : ''}>
                  {RESPUESTA[c.respuesta] ?? c.respuesta}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="t-firma" className={CAJA}>
        <h3 id="t-firma" className="text-base font-semibold">
          {v.firma}
        </h3>
        {v.firmante_nombre && (
          <p>
            {v.firmante_nombre}
            {v.firmante_dni && `, DNI ${v.firmante_dni}`}
            {v.firmado_en && `, ${fechaHora(v.firmado_en)}`}
          </p>
        )}
        {v.firma_motivo && <p className="break-words">{v.firma_motivo}</p>}
        {v.firma_texto && (
          <details className="mt-2">
            <summary className="cursor-pointer text-marca-700 underline">Ver el acta</summary>
            <p className="mt-2 rounded-md bg-fondo p-3 whitespace-pre-line">{v.firma_texto}</p>
          </details>
        )}
      </section>
      {v.fotos.length > 0 && (
        <section aria-labelledby="t-fotos" className={CAJA}>
          <h3 id="t-fotos" className="mb-3 text-base font-semibold">
            Fotos
          </h3>
          <ul className="grid gap-4 sm:grid-cols-3">
            {v.fotos.map((t) => (
              <li key={t}>
                <VistaPrevia href={`/comercio/visitas/${v.id}/${t}`} titulo={FOTO[t] ?? t} className="block w-full">
                  {/* eslint-disable-next-line @next/next/no-img-element -- sale de la API con permiso, sin copia intermedia */}
                  <img
                    src={`/comercio/visitas/${v.id}/${t}`}
                    alt={FOTO[t] ?? t}
                    className="h-56 w-full rounded-md border border-borde object-contain"
                  />
                </VistaPrevia>
                <p className="mt-1 text-suave">{FOTO[t] ?? t}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
