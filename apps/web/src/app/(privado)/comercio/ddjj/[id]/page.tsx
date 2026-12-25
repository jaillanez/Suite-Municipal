import type { Metadata } from 'next';
import Link from 'next/link';

import { EnPaginas } from '@/components/EnPaginas';
import { elegida, Pestanas } from '@/components/Pestanas';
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

export default async function FichaDdjj({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string }>;
}) {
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
    ['Domicilio', datos.domicilio],
    ['Número de comercio', datos.numero_comercio],
    ['Actividad', f.declaracion.actividad],
    ...f.declaracion.declarado.map((d) => [d.etiqueta, d.valor]),
    ['Aclaración', datos.aclaracion],
    ['Firma', `${datos.firmante}, DNI ${datos.dni} (${f.declaracion.caracter.toLowerCase()})`],
    ['Contacto', [datos.correo, datos.telefono].filter(Boolean).join(' · ')],
    ['Código de control', f.declaracion.control],
  ].filter(([, valor]) => valor);

  const [tasa] = f.tasas;
  const arca = { COINCIDE: 'Coincide', NO_COINCIDE: 'No coincide' }[f.arca_resultado];
  const principales = [
    ['Titular', `${datos.nombre}\nCUIT ${cuitConGuiones(datos.cuit)}`],
    f.declaracion.declarado.map((d) => [d.etiqueta, d.valor]).at(datos.ventas === null ? 0 : -1)!,
    ['Encuadre', f.categoria || tasa?.categoria || 'Sin categoría'],
    ['ARCA', arca ?? 'Sin verificar'],
  ];
  const pestanas = [
    { clave: 'declarado', titulo: 'Lo que declaró' },
    { clave: 'papeles', titulo: 'Papeles', cantidad: papeles.length },
    { clave: 'arca', titulo: 'ARCA' },
    { clave: 'tasa', titulo: 'Tasa' },
    ...(f.otras.length > 0 ? [{ clave: 'otras', titulo: 'Otras del CUIT', cantidad: f.otras.length }] : []),
    { clave: 'historial', titulo: 'Historial', cantidad: f.historial.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);

  return (
    <div className="space-y-4">
      <Link href={`/comercio/ddjj?anio=${resumen.ejercicio}`} className="text-sm text-marca-700 underline">
        Volver a las declaraciones
      </Link>
      <section aria-labelledby="t-ficha" className={`mt-2 ${CAJA}`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="t-ficha" className="flex flex-wrap items-center gap-2 text-lg font-semibold">
              N.º {resumen.numero} · {resumen.comercio}
              <span
                className={`rounded-full border px-2 py-0.5 text-xs font-medium ${claseEstadoDdjj(resumen.estado)}`}
              >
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
              <Accion
                accion={aceptar}
                ocultos={{ id }}
                texto="Aceptar"
                titulo="Aceptar la declaración"
                variante="exito"
              >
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
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-sm lg:grid-cols-4">
          {principales.map(([etiqueta, valor]) => (
            <div key={etiqueta}>
              <dt className="text-xs text-suave">{etiqueta}</dt>
              <dd className="whitespace-pre-line break-words font-medium">{valor}</dd>
            </div>
          ))}
        </dl>
        {f.declaracion.motivo && (
          <p className="mt-3 max-h-32 overflow-y-auto whitespace-pre-line rounded-md border border-amber-300 bg-amber-50 p-3 text-sm">
            {f.declaracion.motivo}
          </p>
        )}
      </section>

      <Pestanas base={`/comercio/ddjj/${id}`} pestanas={pestanas} actual={ver} />

      <section aria-label={pestanas.find((p) => p.clave === ver)?.titulo} className={CAJA}>
        {ver === 'declarado' && (
          <dl className="-my-1.5 divide-y divide-borde text-sm">
            {filas.map(([etiqueta, valor]) => (
              <div key={etiqueta} className="grid gap-x-3 py-1.5 sm:grid-cols-[11rem_1fr]">
                <dt className="text-suave">{etiqueta}</dt>
                <dd className="break-words">{valor}</dd>
              </div>
            ))}
          </dl>
        )}
        {ver === 'papeles' && (
          <EnPaginas porPagina={8} className="-my-1.5 divide-y divide-borde text-sm">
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
          </EnPaginas>
        )}
        {ver === 'arca' && (
          <div className="space-y-3">
            {f.arca_resultado ? (
              <div className="text-sm">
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
              <p className="text-sm text-suave">Sin verificar en ARCA.</p>
            )}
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
        )}
        {ver === 'tasa' && (
          <ul className="grid gap-4 text-sm sm:grid-cols-2">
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
        )}
        {ver === 'otras' && (
          <EnPaginas porPagina={8} className="-my-1 text-sm">
            {f.otras.map((o) => (
              <li key={o.id} className="py-1">
                <Link href={`/comercio/ddjj/${o.id}`} className="text-marca-700 underline">
                  {o.numero}
                </Link>{' '}
                {o.comercio} · {o.estado_etiqueta}
              </li>
            ))}
          </EnPaginas>
        )}
        {ver === 'historial' && (
          <EnPaginas porPagina={6} className="-my-1.5 divide-y divide-borde text-sm">
            {[...f.historial].reverse().map((h) => (
              <li key={`${h.en}${h.que}`} className="py-1.5">
                {h.que}
                {h.detalle && `: ${h.detalle}`}
                <p className="text-xs text-suave">
                  {fechaHora(h.en)} · {h.por}
                </p>
              </li>
            ))}
          </EnPaginas>
        )}
      </section>
    </div>
  );
}
