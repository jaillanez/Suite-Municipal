import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { ETIQUETA_HABILITACION, claseAlerta, claseEstado, type FichaHabilitacionApi } from '@/lib/habilitaciones';

import { PorPaginas } from '@/components/PorPaginas';
import { VistaPrevia } from '@/components/VistaPrevia';
import { Accion } from '../../presupuesto/Accion';
import { Pestanas, elegida } from '../../rentas/contribuyentes/Pestanas';
import { pedirInspeccion } from '../../comercio/acciones';
import { darDeBaja, otorgarDefinitiva, prorrogar, registrarDecreto, registrarInspeccion } from '../acciones';
import { accesoHabilitaciones, leer } from '../datos';

export const metadata: Metadata = { title: 'Habilitación · Habilitaciones' };

const ETIQUETA = 'mt-4 block text-sm font-medium';

function CamposDecreto({ prefijo, hoy, firmante }: { prefijo: string; hoy: string; firmante: string }) {
  return (
    <div className="grid gap-x-4 sm:grid-cols-2">
      <div>
        <label htmlFor={`${prefijo}-num`} className={ETIQUETA}>
          Número de decreto
        </label>
        <input
          id={`${prefijo}-num`}
          name="numero"
          type="number"
          min={1}
          max={999999}
          required
          placeholder="1234"
          className={CLASE_CAMPO}
        />
        <p className="mt-1 text-xs text-suave">El que le dio la Intendencia. No se puede repetir en el año.</p>
      </div>
      <div>
        <label htmlFor={`${prefijo}-fecha`} className={ETIQUETA}>
          Fecha del decreto
        </label>
        <CampoFecha id={`${prefijo}-fecha`} name="fecha" required max={hoy} defaultValue={hoy} className={CLASE_CAMPO} />
      </div>
      <div className="sm:col-span-2">
        <label htmlFor={`${prefijo}-firm`} className={ETIQUETA}>
          Firmante
        </label>
        <input
          id={`${prefijo}-firm`}
          name="firmante"
          required
          maxLength={200}
          defaultValue={firmante}
          placeholder="Nombre y cargo"
          className={CLASE_CAMPO}
        />
      </div>
    </div>
  );
}

export default async function FichaHabilitacion({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string | string[] }>;
}) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const r = await leer<FichaHabilitacionApi>(`/api/v1/habilitaciones/${encodeURIComponent(id)}`, 'No pudimos cargar la habilitación.');
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const f = r.datos;
  const h = f.fila;
  const opera = acceso.datos.opera;
  const hoy = acceso.datos.hoy;
  const dadaDeBaja = h.estado === 'SIN_EFECTO';
  // Provisoria (aunque figure vencida): todavía se puede inspeccionar, prorrogar u otorgar la definitiva.
  const enCurso = !f.definitiva_en && !dadaDeBaja;
  const otorgaVigente = f.decretos.find((d) => d.tipo === 'OTORGA' && !d.sin_efecto);
  const p = f.parametros;
  const pestanas = [
    { clave: 'datos', titulo: 'Datos' },
    { clave: 'inspecciones', titulo: 'Inspecciones', cantidad: f.inspecciones.length },
    { clave: 'decretos', titulo: 'Decretos', cantidad: f.decretos.length },
    { clave: 'historial', titulo: 'Historial', cantidad: f.historial.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);

  return (
    <div className="space-y-5">
      <Link href="/habilitaciones" className="text-sm text-marca-700 underline print:hidden">
        ← Volver a las habilitaciones
      </Link>
      <section className="rounded-lg border border-borde bg-white p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold">{h.nombre}</h2>
            <p className="text-sm text-suave">
              {h.domicilio} · {h.rubro} · Código <span className="font-mono">{h.codigo}</span>
            </p>
            <p className="mt-2">
              <span className={`inline-block rounded-full border px-3 py-0.5 text-sm font-medium ${claseEstado(h.estado)}`}>
                {h.estado_etiqueta}
              </span>
              {h.alerta_etiqueta && <span className={`ml-2 text-sm ${claseAlerta(h.alerta)}`}>{h.alerta_etiqueta}</span>}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {!dadaDeBaja && (
              <Link
                href={`/habilitaciones/${h.id}/certificado`}
                className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
              >
                Certificado con QR
              </Link>
            )}
            {opera && enCurso && (
              <>
                {!f.inspeccion_conforme && !f.inspeccion_pedida_en && (
                  <Accion
                    accion={pedirInspeccion}
                    ocultos={{ habilitacion: h.id }}
                    texto="Mandar a inspeccionar"
                    titulo="Mandar a inspeccionar"
                    descripcion="Aparece entre las inspecciones pedidas para sumarla a una ruta."
                    variante="principal"
                    textoConfirmar="Mandar"
                  />
                )}
                <Accion
                  accion={registrarInspeccion}
                  ocultos={{ habilitacion: h.id }}
                  texto="Registrar inspección"
                  titulo="Registrar el resultado de la inspección"
                  descripcion={`Lo que trae el inspector. Si no es conforme, el comercio tiene ${p.dias_subsanar} días para subsanar.`}
                  observacion="opcional"
                  etiquetaObservacion="Observaciones del inspector"
                  textoConfirmar="Registrar"
                  ancho="40rem"
                >
                  <div className="grid gap-x-4 sm:grid-cols-2">
                    <div>
                      <label htmlFor="i-fecha" className={ETIQUETA}>
                        Fecha de la inspección
                      </label>
                      <CampoFecha id="i-fecha" name="fecha" required max={hoy} min={f.provisoria_en} defaultValue={hoy} className={CLASE_CAMPO} />
                    </div>
                    <div>
                      <label htmlFor="i-insp" className={ETIQUETA}>
                        Inspector
                      </label>
                      <input id="i-insp" name="inspector" required maxLength={120} placeholder="Nombre y apellido" className={CLASE_CAMPO} />
                    </div>
                  </div>
                  <fieldset className="mt-4">
                    <legend className="text-sm font-medium">Resultado</legend>
                    <label className="mt-1 flex items-center gap-2 text-sm">
                      <input type="radio" name="resultado" value="conforme" required /> Conforme
                    </label>
                    <label className="mt-1 flex items-center gap-2 text-sm">
                      <input type="radio" name="resultado" value="observaciones" /> Con observaciones (no conforme)
                    </label>
                  </fieldset>
                  <label htmlFor="i-acta" className={ETIQUETA}>
                    Acta escaneada <span className="font-normal text-suave">(opcional, PDF o foto)</span>
                  </label>
                  <CampoArchivo id="i-acta" name="acta" accept="application/pdf,image/jpeg,image/png,image/webp" />
                </Accion>
                {f.prorroga === null && (
                  <Accion
                    accion={prorrogar}
                    ocultos={{ habilitacion: h.id }}
                    texto="Prorrogar"
                    titulo="Prorrogar la provisoria"
                    descripcion={`Suma ${p.prorroga_dias} días al vencimiento. Se permiten ${p.max_prorrogas} prórroga(s); usadas: ${f.prorrogas_usadas}.`}
                    observacion="obligatoria"
                    etiquetaObservacion="Motivo de la prórroga"
                  />
                )}
                {f.definitiva === null && (
                  <Accion
                    accion={otorgarDefinitiva}
                    ocultos={{ habilitacion: h.id }}
                    texto="Otorgar definitiva"
                    titulo="Otorgar la habilitación definitiva"
                    descripcion={
                      p.definitiva_vence
                        ? `La definitiva vence a los ${p.definitiva_vigencia_dias} días. Después se registra el decreto.`
                        : 'La definitiva no vence. Después se registra el decreto con el número que dé la Intendencia.'
                    }
                    variante="exito"
                  />
                )}
              </>
            )}
            {opera && f.definitiva_en && !dadaDeBaja && (
              <Accion
                accion={registrarDecreto}
                ocultos={{ habilitacion: h.id }}
                texto={otorgaVigente ? 'Corregir decreto' : 'Registrar decreto'}
                titulo={otorgaVigente ? 'Registrar un decreto que corrige al anterior' : 'Registrar el decreto de habilitación'}
                descripcion={
                  otorgaVigente
                    ? `El decreto ${otorgaVigente.numero} queda sin efecto (se conserva en el historial).`
                    : 'El texto sale de la plantilla de Configuración con los datos del comercio.'
                }
                variante={otorgaVigente ? 'secundario' : 'principal'}
                textoConfirmar="Registrar"
                ancho="40rem"
              >
                {otorgaVigente && <input type="hidden" name="deja_sin_efecto" value={otorgaVigente.id} />}
                <CamposDecreto prefijo="d" hoy={hoy} firmante={f.firmante_sugerido} />
              </Accion>
            )}
            {opera && !dadaDeBaja && (
              <Accion
                accion={darDeBaja}
                ocultos={{ habilitacion: h.id }}
                texto="Dar de baja"
                titulo="Dar de baja la habilitación"
                descripcion="Se registra el decreto de baja y la habilitación queda sin efecto. Al titular le llega un correo con el motivo. No se puede deshacer."
                observacion="obligatoria"
                etiquetaObservacion="Motivo (lo lee el titular)"
                variante="peligro"
                textoConfirmar="Dar de baja"
                ancho="40rem"
              >
                <CamposDecreto prefijo="b" hoy={hoy} firmante={f.firmante_sugerido} />
              </Accion>
            )}
          </div>
        </div>
        {opera && enCurso && (f.prorroga || f.definitiva) && (
          <ul className="mt-3 space-y-1 text-xs text-suave">
            {f.definitiva && <li>Definitiva: {f.definitiva}</li>}
            {f.prorroga && <li>Prórroga: {f.prorroga}</li>}
          </ul>
        )}
        {f.inspeccion_pedida_en && enCurso && (
          <p className="mt-3 text-sm">
            Inspección pedida el {fechaHora(f.inspeccion_pedida_en)}.{' '}
            {opera && (
              <Link href="/comercio/inspecciones/rutas/nueva" className="text-marca-700 underline">
                Armar una ruta
              </Link>
            )}
          </p>
        )}
        {f.observaciones && (
          <div className="mt-3 rounded-md bg-amber-50 p-3 text-sm">
            <p className="font-medium">Observaciones a subsanar</p>
            <p className="mt-1 whitespace-pre-line">{f.observaciones}</p>
            {h.subsanar_hasta && <p className="mt-1">Plazo: {fechaCalendario(h.subsanar_hasta)}</p>}
          </div>
        )}
      </section>

      <Pestanas base={`/habilitaciones/${h.id}`} pestanas={pestanas} actual={ver} />

        {ver === 'datos' && (
          <section className="rounded-lg border border-borde bg-white p-4 sm:p-5" aria-labelledby="t-datos">
            <h3 id="t-datos" className="font-semibold">
              Datos
            </h3>
            <dl className="mt-3 grid grid-cols-[9rem_1fr] gap-x-3 gap-y-1.5 text-sm">
              <dt className="text-suave">Provisoria desde</dt>
              <dd>{fechaCalendario(f.provisoria_en)}</dd>
              <dt className="text-suave">Definitiva desde</dt>
              <dd>{f.definitiva_en ? fechaCalendario(f.definitiva_en) : '—'}</dd>
              <dt className="text-suave">Vence</dt>
              <dd>{h.vence_el ? fechaCalendario(h.vence_el) : 'No vence'}</dd>
              <dt className="text-suave">Prórrogas usadas</dt>
              <dd>{f.prorrogas_usadas}</dd>
              <dt className="text-suave">Vigente</dt>
              <dd>{f.vigente ? 'Sí' : 'No'}</dd>
              <dt className="text-suave">Titular</dt>
              <dd>{f.titular}</dd>
              <dt className="text-suave">Contacto</dt>
              <dd>
                {f.telefono} · {f.email}
              </dd>
              <dt className="text-suave">Comercio</dt>
              <dd>
                {f.comercio ? (
                  <Link href={`/comercio/padron/${f.comercio.id}`} prefetch={false} className="text-marca-700 underline">
                    {f.comercio.nombre}
                  </Link>
                ) : (
                  'Sin unir al padrón (se une en la solicitud)'
                )}
              </dd>
              <dt className="text-suave">Solicitud</dt>
              <dd>
                <Link href={`/habilitaciones/solicitudes/${f.solicitud_id}`} className="text-marca-700 underline">
                  {f.solicitud_numero}
                </Link>
              </dd>
            </dl>
            {f.requisitos_rubro.length > 0 && (
              <div className="mt-4 rounded-md bg-fondo p-3 text-sm">
                <p className="font-medium">Requisitos del rubro</p>
                <ul className="mt-1 list-disc pl-5">
                  {f.requisitos_rubro.map((q) => (
                    <li key={q}>{q}</li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        {ver === 'inspecciones' && (
          <section className="rounded-lg border border-borde bg-white p-4 sm:p-5" aria-labelledby="t-insp">
            <h3 id="t-insp" className="font-semibold">
              Inspecciones
            </h3>
            {f.inspecciones.length === 0 ? (
              <p className="mt-2 text-sm text-suave">
                {p.inspeccion_obligatoria
                  ? 'Todavía no hay inspecciones. Hace falta una conforme para la definitiva.'
                  : 'Todavía no hay inspecciones.'}
              </p>
            ) : (
              <ul className="mt-2 divide-y divide-borde text-sm">
                {f.inspecciones.map((i) => (
                  <li key={i.id} className="py-2">
                    <p>
                      <span className={i.conforme ? 'font-medium text-exito' : 'font-medium text-amber-900'}>
                        {i.conforme ? 'Conforme' : 'Con observaciones'}
                      </span>{' '}
                      · {fechaCalendario(i.fecha)} · {i.inspector}
                    </p>
                    {i.observaciones && <p className="whitespace-pre-line text-suave">{i.observaciones}</p>}
                    {i.acta_nombre && (
                      <VistaPrevia href={`/habilitaciones/actas/${i.id}`} titulo="Acta de inspección" detalle={i.acta_nombre}>
                        Acta: {i.acta_nombre}
                      </VistaPrevia>
                    )}
                    <p className="text-xs text-suave">
                      Cargó {i.registrada_por} el {fechaHora(i.registrada_en)}
                    </p>
                  </li>
                ))}
              </ul>
            )}
            {f.visitas.length > 0 && (
              <>
                <h4 className="mt-4 text-sm font-medium">En rutas</h4>
                <ul className="divide-y divide-borde text-sm">
                  {f.visitas.map((v) => (
                    <li key={`${v.ruta_id}-${v.fecha}`} className="py-2">
                      <Link href={`/comercio/inspecciones/rutas/${v.ruta_id}`} prefetch={false} className="text-marca-700 underline">
                        Ruta del {fechaCalendario(v.fecha)}
                      </Link>{' '}
                      · {v.inspector || 'Sin inspector'} · {v.resultado_etiqueta}
                      {v.relevamiento_id && (
                        <>
                          {' · '}
                          <Link
                            href={`/comercio/inspecciones/visitas/${v.relevamiento_id}`}
                            prefetch={false}
                            className="text-marca-700 underline"
                          >
                            Ver la visita
                          </Link>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        )}

        {ver === 'decretos' && (
          <section className="rounded-lg border border-borde bg-white p-4 sm:p-5" aria-labelledby="t-dec">
          <h3 id="t-dec" className="font-semibold">
            Decretos
          </h3>
          {f.decretos.length === 0 ? (
            <p className="mt-2 text-sm text-suave">
              {f.definitiva_en ? 'Falta registrar el decreto.' : 'El decreto se registra después de otorgar la definitiva.'}
            </p>
          ) : (
            <ul className="mt-2 divide-y divide-borde text-sm">
              {f.decretos.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div>
                    <p className={d.sin_efecto ? 'text-suave line-through' : 'font-medium'}>
                      Decreto {d.numero} · {d.tipo === 'BAJA' ? 'Baja' : 'Otorga la habilitación'} · {fechaCalendario(d.fecha)}
                    </p>
                    <p className="text-xs text-suave">
                      Firma: {d.firmante}
                      {d.deja_sin_efecto && ` · Deja sin efecto el ${d.deja_sin_efecto}`}
                      {d.sin_efecto && ' · Sin efecto'} · Cargó {d.registrado_por}
                    </p>
                  </div>
                  <Link href={`/habilitaciones/decretos/${d.id}`} className="text-marca-700 underline">
                    Ver para imprimir
                  </Link>
                </li>
              ))}
            </ul>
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
            renglones={f.historial.map((x, i) => (
              <li key={i} className="border-l-2 border-borde pl-3">
                <p>
                  <span className="font-medium">{ETIQUETA_HABILITACION[x.estado_nuevo] ?? x.estado_nuevo}</span>{' '}
                  <span className="text-suave">
                    · {fechaHora(x.fecha)} · {x.por}
                  </span>
                </p>
                {x.detalle && <p className="whitespace-pre-line text-suave">{x.detalle}</p>}
              </li>
            ))}
          />
        </section>
        )}

        </div>
  );
}
