import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaHora } from '@/lib/fechas';
import { ETIQUETA_SOLICITUD, claseEstado, porPapel, tamano, type SolicitudDetalleApi } from '@/lib/habilitaciones';

import { PorPaginas } from '@/components/PorPaginas';
import { VistaPrevia } from '@/components/VistaPrevia';
import { Accion } from '../../../presupuesto/Accion';
import { Pestanas, elegida } from '../../../rentas/contribuyentes/Pestanas';
import { cambiarEstadoSolicitud, emitirProvisoria, revisarCorreo, separarSolicitud, tomarSolicitud, unificarSolicitudes } from '../../acciones';
import { accesoHabilitaciones, leer } from '../../datos';
import { UnirComercio } from './UnirComercio';

export const metadata: Metadata = { title: 'Solicitud · Habilitaciones' };

/** Qué explica cada paso en la ventana de confirmación. */
const AYUDA_PASO: Record<string, string> = {
  EN_REVISION: 'La solicitud queda en revisión del área.',
  FALTA_DOCUMENTACION:
    'Al titular le llega un correo con lo que escribas y un enlace para adjuntar los papeles. Al adjuntarlos, la solicitud vuelve a revisión.',
  APROBADA: 'La solicitud está completa. Después se emite la habilitación provisoria.',
  RECHAZADA: 'Es definitivo: al titular le llega un correo con el motivo.',
};

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <>
      <dt className="text-suave">{etiqueta}</dt>
      <dd>{valor || '—'}</dd>
    </>
  );
}

export default async function FichaSolicitud({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string | string[] }>;
}) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const r = await leer<SolicitudDetalleApi>(
    `/api/v1/habilitaciones/solicitudes/${encodeURIComponent(id)}`,
    'No pudimos cargar la solicitud.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const s = r.datos;
  const opera = acceso.datos.opera;
  const requiereMotivo = new Set(s.requieren_motivo);
  const pestanas = [
    { clave: 'datos', titulo: 'Datos' },
    { clave: 'papeles', titulo: 'Papeles', cantidad: s.archivos.length },
    { clave: 'historial', titulo: 'Historial', cantidad: s.historial.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);

  return (
    <div className="space-y-5">
      <Link href="/habilitaciones/solicitudes" className="text-sm text-marca-700 underline">
        ← Volver a las solicitudes
      </Link>
      <section className="rounded-lg border border-borde bg-white p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold">
              Solicitud {s.fila.numero} · {s.fila.nombre}
            </h2>
            <p className="mt-1">
              <span className={`inline-block rounded-full border px-3 py-0.5 text-sm font-medium ${claseEstado(s.fila.estado)}`}>
                {s.fila.estado_etiqueta}
              </span>
              <span className="ml-2 text-sm text-suave">
                Presentada el {fechaHora(s.fila.presentada_en)}
                {s.fila.origen === 'MANUAL' ? ' (cargada por el área)' : ' (formulario público)'}
                {s.fila.tomada_por && ` · La atiende: ${s.fila.tomada_por}`}
              </span>
            </p>
          </div>
          {opera && (
            <div className="flex flex-wrap gap-2">
              {s.pasos.length > 0 && !s.fila.tomada_por && (
                <Accion
                  accion={tomarSolicitud}
                  ocultos={{ solicitud: s.fila.id }}
                  texto="Tomar"
                  titulo="Tomar la solicitud"
                  descripcion="Queda a tu nombre para que el resto del área sepa quién la atiende."
                />
              )}
              {s.repetidas.length > 0 && (
                <Accion
                  accion={unificarSolicitudes}
                  ocultos={{ solicitud: s.fila.id }}
                  texto="Unificar repetidas"
                  titulo="Unificar solicitudes repetidas"
                  descripcion={`Queda esta, la ${s.fila.numero}, con los papeles y el historial de las que marques. Se pueden volver a separar.`}
                  textoConfirmar="Unificar"
                  ancho="40rem"
                >
                  <fieldset className="mt-4 text-sm">
                    <legend className="font-medium">Otras solicitudes del mismo titular</legend>
                    <div className="mt-2 max-h-72 divide-y divide-borde overflow-y-auto">
                      {s.repetidas.map((r) => (
                        <label key={r.id} className="flex items-start gap-3 py-2">
                          <input type="checkbox" name="repetida" value={r.id} className="mt-1" />
                          <span>
                            <span className="block font-medium">
                              {r.numero} · {r.nombre}
                            </span>
                            <span className="block text-suave">
                              {r.domicilio} · {r.rubro} · {fechaHora(r.presentada_en)}
                            </span>
                          </span>
                        </label>
                      ))}
                    </div>
                  </fieldset>
                </Accion>
              )}
              {s.unificada_en && (
                <Accion
                  accion={separarSolicitud}
                  ocultos={{ solicitud: s.fila.id }}
                  texto="Separar"
                  titulo="Separar la solicitud"
                  descripcion={`Deja de estar unificada en la ${s.unificada_en.numero} y vuelve a la bandeja con sus papeles.`}
                />
              )}
              {s.pasos.map((p) => (
                <Accion
                  key={p.valor}
                  accion={cambiarEstadoSolicitud}
                  ocultos={{ solicitud: s.fila.id, estado: p.valor }}
                  texto={p.etiqueta}
                  titulo={`Pasar a «${p.etiqueta.toLowerCase()}»`}
                  descripcion={AYUDA_PASO[p.valor]}
                  observacion={requiereMotivo.has(p.valor) ? 'obligatoria' : 'no'}
                  etiquetaObservacion={p.valor === 'RECHAZADA' ? 'Motivo del rechazo (lo lee el titular)' : 'Qué falta (lo lee el titular)'}
                  variante={p.valor === 'RECHAZADA' ? 'peligro' : p.valor === 'APROBADA' ? 'exito' : 'secundario'}
                  textoConfirmar="Confirmar"
                />
              ))}
              {s.fila.estado === 'APROBADA' && !s.habilitacion_id && (
                <Accion
                  accion={emitirProvisoria}
                  ocultos={{ solicitud: s.fila.id }}
                  texto="Emitir provisoria"
                  titulo="Emitir la habilitación provisoria"
                  descripcion="Se crea la habilitación con su código de verificación y corre el plazo de la provisoria. Al titular le llega el código por correo."
                  variante="principal"
                />
              )}
            </div>
          )}
        </div>
        {s.unificada_en && (
          <p className="mt-3 text-sm">
            Unificada en la{' '}
            <Link href={`/habilitaciones/solicitudes/${s.unificada_en.id}`} className="font-medium text-marca-700 underline">
              solicitud {s.unificada_en.numero}
            </Link>
            : el trámite sigue en esa.
          </p>
        )}
        {s.unificadas.length > 0 && (
          <p className="mt-3 text-sm">
            Incluye las repetidas{' '}
            {s.unificadas.map((u, i) => (
              <span key={u.id}>
                {i > 0 && ', '}
                <Link href={`/habilitaciones/solicitudes/${u.id}`} prefetch={false} className="text-marca-700 underline">
                  {u.numero}
                </Link>
              </span>
            ))}
          </p>
        )}
        {s.habilitacion_id && (
          <p className="mt-3 text-sm">
            <Link href={`/habilitaciones/${s.habilitacion_id}`} className="font-medium text-marca-700 underline">
              Ver la habilitación
            </Link>
          </p>
        )}
        {s.motivo && (
          <div className="mt-3 rounded-md bg-fondo p-3 text-sm">
            <p className="font-medium">Lo que se le dijo al titular</p>
            <p className="mt-1 whitespace-pre-line">{s.motivo}</p>
          </div>
        )}
      </section>

      <Pestanas base={`/habilitaciones/solicitudes/${s.fila.id}`} pestanas={pestanas} actual={ver} />

        {ver === 'datos' && (
          <section className="rounded-lg border border-borde bg-white p-4 sm:p-5" aria-labelledby="t-datos">
            <h3 id="t-datos" className="font-semibold">
              Datos
            </h3>
            <dl className="mt-3 grid grid-cols-[9rem_1fr] gap-x-3 gap-y-1.5 text-sm">
              <Dato etiqueta="Titular" valor={`${s.titular_nombre} ${s.titular_apellido}`} />
              <Dato etiqueta="DNI" valor={s.dni} />
              <Dato etiqueta="Razón social" valor={s.razon_social} />
              <Dato etiqueta="Nombre de fantasía" valor={s.nombre_fantasia} />
              <Dato etiqueta="Rubro" valor={s.fila.rubro} />
              <Dato etiqueta="Domicilio" valor={`${s.calle} ${s.numero_puerta}`} />
              <Dato etiqueta="Nomenclatura" valor={s.nomenclatura_catastral} />
              <Dato etiqueta="Teléfono" valor={s.telefono} />
              <Dato etiqueta="Correo" valor={s.email} />
            </dl>
            {(s.correo_compartido || s.correo_revisado) && (
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
                <p>
                  <span className="text-suave">Mi cuenta: </span>
                  {s.correo_revisado ? 'se ve, revisado por Comercio' : 'no se ve, porque este correo figura con más de un DNI'}
                </p>
                {opera && (
                  <Accion
                    accion={revisarCorreo}
                    ocultos={{ solicitud: s.fila.id, mostrar: s.correo_revisado ? 'no' : 'si' }}
                    texto={s.correo_revisado ? 'Dejar de mostrar' : 'Mostrar en Mi cuenta'}
                    titulo={s.correo_revisado ? 'Dejar de mostrar en Mi cuenta' : 'Mostrar en Mi cuenta'}
                    descripcion={
                      s.correo_revisado
                        ? 'Quien tenga este correo ya no la va a ver. El código de seguimiento sigue sirviendo.'
                        : `Quien tenga el correo ${s.email} va a ver esta solicitud y podrá sumarle papeles. Confirmá antes con el titular que ese correo es suyo o de quien lo representa.`
                    }
                  />
                )}
              </div>
            )}
            <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-borde pt-3 text-sm">
              <p>
                <span className="text-suave">Comercio del padrón: </span>
                {s.comercio ? (
                  <Link href={`/comercio/padron/${s.comercio.id}`} prefetch={false} className="text-marca-700 underline">
                    {s.comercio.nombre}
                  </Link>
                ) : (
                  'sin unir'
                )}
              </p>
              {opera && <UnirComercio solicitud={s.fila.id} unido={s.comercio?.id ?? ''} sugerencia={s.fila.nombre} />}
            </div>
            {s.requisitos_rubro.length > 0 && (
              <div className="mt-4 rounded-md bg-fondo p-3 text-sm">
                <p className="font-medium">Requisitos del rubro (a controlar)</p>
                <ul className="mt-1 list-disc pl-5">
                  {s.requisitos_rubro.map((q) => (
                    <li key={q}>{q}</li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        {ver === 'papeles' && (
          <section className="rounded-lg border border-borde bg-white p-4 sm:p-5" aria-labelledby="t-papeles">
            <h3 id="t-papeles" className="font-semibold">
              Papeles presentados
            </h3>
            {s.archivos.length === 0 ? (
              <p className="mt-2 text-sm text-suave">No hay papeles adjuntos.</p>
            ) : (
              <dl className="mt-2 divide-y divide-borde text-sm">
                {porPapel(s.archivos).map(([papel, archivos]) => (
                  <div key={papel} className="gap-x-4 py-2 sm:grid sm:grid-cols-[16rem_1fr]">
                    <dt className="font-medium">{papel}</dt>
                    <dd>
                      <ul>
                        {archivos.map((a) => (
                          <li key={a.id} className="flex flex-wrap items-baseline gap-x-2 py-0.5">
                            <VistaPrevia
                              href={`/habilitaciones/archivos/${a.id}`}
                              titulo={papel}
                              detalle={`${a.nombre_archivo} · ${tamano(a.tamano)} · ${fechaHora(a.subido_en)} · ${a.subido_por}`}
                              className="max-w-full truncate text-left text-marca-700 underline sm:max-w-72"
                            >
                              {a.nombre_archivo}
                            </VistaPrevia>
                            <span className="text-xs text-suave">
                              {fechaHora(a.subido_en)}
                              {a.solicitud && ` · de la ${a.solicitud}`}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
        )}

        {ver === 'historial' && (
          <section className="rounded-lg border border-borde bg-white p-4 sm:p-5" aria-labelledby="t-hist">
          <h3 id="t-hist" className="font-semibold">
            Historial
          </h3>
          <PorPaginas
            className="mt-2 space-y-2 text-sm"
            renglones={s.historial.map((h, i) => (
              <li key={i} className="border-l-2 border-borde pl-3">
                <p>
                  <span className="font-medium">{ETIQUETA_SOLICITUD[h.estado_nuevo] ?? h.estado_nuevo}</span>{' '}
                  <span className="text-suave">
                    · {fechaHora(h.fecha)} · {h.por}
                    {h.solicitud && ` · solicitud ${h.solicitud}`}
                  </span>
                </p>
                {h.detalle && <p className="whitespace-pre-line text-suave">{h.detalle}</p>}
              </li>
            ))}
          />
        </section>
        )}

        </div>
  );
}
