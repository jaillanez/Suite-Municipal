import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/lib/clases';
import { claseEstadoDdjj, cuitConGuiones, type FichaDdjjApi } from '@/lib/declaraciones';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { tamano } from '@/lib/habilitaciones';
import { pesos } from '@/lib/presupuesto';

import { leer } from '../../../habilitaciones/datos';
import { Accion } from '../../../presupuesto/Accion';
import { aceptar, anotarArca, devolver, reabrir } from '../acciones';
import { DDJJ } from '../datos';

export const metadata: Metadata = { title: 'Declaración jurada · Comercio' };

const CAJA = 'rounded-md border border-borde bg-white p-4';

export default async function FichaDdjj({ params }: { params: Promise<{ id: string }> }) {
  const id = encodeURIComponent((await params).id);
  const r = await leer<FichaDdjjApi>(`${DDJJ}/${id}`, 'No pudimos cargar la declaración.');
  if (!r.ok) {
    return (
      <p role="alert" className={`${CAJA} text-error`}>
        {r.mensaje}
      </p>
    );
  }
  const f = r.datos;
  const { resumen, datos, papeles } = f.declaracion;
  const enRevision = resumen.estado === 'PRESENTADA';
  const conZona = f.tasas.some((t) => t.zona);
  const zonas = [...new Set(f.comercios.map((c) => c.zona).filter(Boolean))];
  const filas = [
    ['Titular', datos.nombre],
    ['CUIT', cuitConGuiones(datos.cuit)],
    ['Domicilio', datos.domicilio],
    ['Número de comercio', datos.numero_comercio],
    ['Actividad', f.declaracion.actividad],
    ...f.declaracion.declarado.map((d) => [d.etiqueta, d.valor]),
    ['Aclaración', datos.aclaracion],
    ['Firma', `${datos.firmante}, DNI ${datos.dni} (${f.declaracion.caracter.toLowerCase()})`],
    ['Contacto', [datos.correo, datos.telefono].filter(Boolean).join(' · ')],
    ['Código de control', f.declaracion.control],
  ].filter(([, valor]) => valor);

  return (
    <div className="space-y-4">
      <Link href={`/comercio/ddjj?anio=${resumen.ejercicio}`} className="text-sm text-marca-700 underline">
        Volver a las declaraciones
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold">
            N.º {resumen.numero} · {resumen.comercio}
            <span className={`rounded-full border px-2 py-0.5 text-xs font-medium ${claseEstadoDdjj(resumen.estado)}`}>
              {resumen.estado_etiqueta}
            </span>
          </h2>
          <p className="text-sm text-suave">
            Presentada el {fechaCalendario(resumen.presentada_el)}
            {f.origen === 'PAPEL' ? ', en papel' : ', por internet'}
            {f.declaracion.rectifica && `. Corrige la n.º ${f.declaracion.rectifica}`}
            {resumen.fuera_de_termino && <span className="text-error"> · Fuera de término</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href={`/comercio/ddjj/${id}/comprobante`}
            target="_blank"
            rel="noreferrer"
            className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
          >
            Comprobante
          </a>
          {enRevision && (
            <Accion
              accion={devolver}
              ocultos={{ id, estado: 'OBSERVADA' }}
              texto="Pedir corrección"
              titulo="Pedir una corrección"
              observacion="obligatoria"
              etiquetaObservacion="Qué tiene que corregir (le llega por correo)"
            />
          )}
          {(enRevision || resumen.estado === 'OBSERVADA') && (
            <Accion
              accion={devolver}
              ocultos={{ id, estado: 'RECHAZADA' }}
              texto="Rechazar"
              titulo="Rechazar la declaración"
              observacion="obligatoria"
              etiquetaObservacion="Motivo (le llega por correo)"
              variante="peligro"
            />
          )}
          {enRevision && (
            <Accion accion={aceptar} ocultos={{ id }} texto="Aceptar" titulo="Aceptar la declaración" variante="exito">
              {conZona && (
                <label className="mt-3 block text-sm font-medium">
                  Zona
                  <select
                    name="zona"
                    required
                    defaultValue={zonas.length === 1 ? zonas[0] : ''}
                    className={CLASE_CAMPO}
                  >
                    <option value="">Elegir</option>
                    {f.tasas.map((t) => (
                      <option key={t.zona} value={t.zona}>
                        Zona {t.zona}
                        {t.total ? `: ${pesos(t.total)} por mes` : ''}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {f.comercios.length > 0 ? (
                <label className="mt-3 block text-sm font-medium">
                  Pasar lo declarado a la ficha de
                  <select
                    name="comercio"
                    defaultValue={f.comercios.length === 1 ? f.comercios[0]!.id : ''}
                    className={CLASE_CAMPO}
                  >
                    <option value="">Ninguna</option>
                    {f.comercios.map((c) => (
                      <option key={c.id} value={c.id}>
                        {[c.nombre, c.domicilio].filter(Boolean).join(' · ')}
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                <p className="mt-3 text-sm text-suave">No hay comercios cargados con ese CUIT.</p>
              )}
            </Accion>
          )}
          {['ACEPTADA', 'RECHAZADA'].includes(resumen.estado) && (
            <Accion
              accion={reabrir}
              ocultos={{ id }}
              texto="Volver a revisar"
              titulo="Volver a revisar"
              observacion="obligatoria"
              etiquetaObservacion="Motivo"
            />
          )}
        </div>
      </div>
      {f.declaracion.motivo && (
        <p className="whitespace-pre-line rounded-md border border-amber-300 bg-amber-50 p-3 text-sm">
          {f.declaracion.motivo}
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <section aria-labelledby="t-declarado" className={CAJA}>
          <h3 id="t-declarado" className="font-semibold">
            Lo que declaró
          </h3>
          <dl className="mt-2 divide-y divide-borde text-sm">
            {filas.map(([etiqueta, valor]) => (
              <div key={etiqueta} className="grid gap-x-3 py-1.5 sm:grid-cols-[11rem_1fr]">
                <dt className="text-suave">{etiqueta}</dt>
                <dd className="break-words">{valor}</dd>
              </div>
            ))}
          </dl>
        </section>

        <div className="space-y-4">
          <section aria-labelledby="t-papeles" className={CAJA}>
            <h3 id="t-papeles" className="font-semibold">
              Papeles
            </h3>
            <ul className="mt-2 divide-y divide-borde text-sm">
              {papeles.map((p) => (
                <li key={p.id} className="py-1.5">
                  <a
                    href={`/comercio/ddjj/archivos/${p.id}`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-marca-700 underline"
                  >
                    {p.etiqueta}
                  </a>
                  <p className="break-words text-xs text-suave">
                    {p.nombre} · {tamano(p.tamano)}
                  </p>
                </li>
              ))}
            </ul>
          </section>

          <section aria-labelledby="t-arca" className={CAJA}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="t-arca" className="font-semibold">
                ARCA
              </h3>
              {enRevision && (
                <Accion
                  accion={anotarArca}
                  ocultos={{ id }}
                  texto="Anotar la comparación"
                  titulo="Comparar con la constancia de ARCA"
                  textoConfirmar="Guardar"
                >
                  <fieldset className="mt-3 space-y-2 text-sm">
                    <legend className="mb-1">¿El CUIT, el nombre y la condición coinciden con la constancia?</legend>
                    <label className="flex items-center gap-2">
                      <input type="radio" name="resultado" value="COINCIDE" required /> Coinciden
                    </label>
                    <label className="flex items-center gap-2">
                      <input type="radio" name="resultado" value="NO_COINCIDE" required /> No coinciden
                    </label>
                  </fieldset>
                  <label className="mt-3 block text-sm font-medium">
                    Qué no coincide
                    <textarea name="detalle" rows={2} maxLength={1000} className={CLASE_CAMPO} />
                  </label>
                </Accion>
              )}
            </div>
            {f.arca_resultado ? (
              <div className="mt-1 text-sm">
                <p className={f.arca_resultado === 'COINCIDE' ? 'text-exito' : 'text-error'}>
                  {f.arca_resultado === 'COINCIDE' ? 'Coincide' : 'No coincide'}
                  {f.arca_detalle && `: ${f.arca_detalle}`}
                </p>
                <p className="text-xs text-suave">
                  Comparado a mano por {f.arca_por}
                  {f.arca_en && `, ${fechaHora(f.arca_en)}`}
                </p>
              </div>
            ) : (
              <p className="mt-1 text-sm text-suave">Sin verificar en ARCA.</p>
            )}
          </section>

          <section aria-labelledby="t-tasa" className={CAJA}>
            <h3 id="t-tasa" className="font-semibold">
              {f.categoria || f.tasas[0]?.categoria || 'Tasa'}
            </h3>
            <ul className="mt-2 space-y-2 text-sm">
              {f.tasas
                .filter((t) => !f.zona || t.zona === f.zona)
                .map((t) => (
                  <li key={t.zona}>
                    <span className="font-medium">
                      {t.zona ? `Zona ${t.zona}: ` : ''}
                      {t.total ? `${pesos(t.total)} por mes` : 'sin calcular'}
                    </span>
                    {[...t.pasos, ...t.avisos].map((p) => (
                      <p key={p} className="text-xs text-suave">
                        {p}
                      </p>
                    ))}
                  </li>
                ))}
            </ul>
          </section>
        </div>
      </div>

      {f.otras.length > 0 && (
        <section aria-labelledby="t-otras" className={CAJA}>
          <h3 id="t-otras" className="font-semibold">
            Otras del mismo CUIT
          </h3>
          <ul className="mt-2 text-sm">
            {f.otras.map((o) => (
              <li key={o.id} className="py-1">
                <Link href={`/comercio/ddjj/${o.id}`} className="text-marca-700 underline">
                  {o.numero}
                </Link>{' '}
                {o.comercio} · {o.estado_etiqueta}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="t-historial" className={CAJA}>
        <h3 id="t-historial" className="font-semibold">
          Historial
        </h3>
        <ul className="mt-2 divide-y divide-borde text-sm">
          {f.historial.map((h) => (
            <li key={`${h.en}${h.que}`} className="py-1.5">
              {h.que}
              {h.detalle && `: ${h.detalle}`}
              <p className="text-xs text-suave">
                {fechaHora(h.en)} · {h.por}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
