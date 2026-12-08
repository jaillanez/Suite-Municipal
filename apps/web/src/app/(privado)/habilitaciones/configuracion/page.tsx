import type { Metadata } from 'next';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaHora } from '@/lib/fechas';
import {
  vistaPreviaDecreto,
  type CalleApi,
  type ConfigHabilitacionesApi,
  type DocumentoHabilitacionApi,
  type RubroHabilitacionApi,
} from '@/lib/habilitaciones';

import { Accion } from '../../presupuesto/Accion';
import {
  guardarCalle,
  guardarConfiguracion,
  guardarDocumento,
  guardarRequisito,
  guardarRubro,
  importarCalles,
} from '../acciones';
import { accesoHabilitaciones, leer } from '../datos';

export const metadata: Metadata = { title: 'Configuración · Habilitaciones' };

const ETIQUETA = 'mt-4 block text-sm font-medium';
const SECCION = 'rounded-lg border border-borde bg-white p-4';
const EJEMPLO = {
  numero: '1234',
  anio: '2026',
  fecha: '08/12/2026',
  nombre: 'Almacén Don Pepe',
  rubro: 'Almacén',
  domicilio: 'Av. Libertador 123',
  firmante: 'Intendente Municipal',
};

function Error({ mensaje }: { mensaje: string }) {
  return (
    <p role="alert" className="mt-3 text-sm text-error">
      {mensaje}
    </p>
  );
}

export default async function ConfiguracionHabilitaciones() {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera, configura } = acceso.datos;
  const [config, calles, rubros, documentos] = await Promise.all([
    leer<ConfigHabilitacionesApi>('/api/v1/habilitaciones/configuracion', 'No pudimos cargar la configuración.'),
    leer<CalleApi[]>('/api/v1/habilitaciones/calles', 'No pudimos cargar las calles.'),
    leer<RubroHabilitacionApi[]>('/api/v1/habilitaciones/rubros', 'No pudimos cargar los rubros.'),
    leer<DocumentoHabilitacionApi[]>('/api/v1/habilitaciones/documentos', 'No pudimos cargar los papeles.'),
  ]);
  if (!config.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {config.mensaje}
      </p>
    );
  }
  const c = config.datos;
  const p = c.parametros;
  const nombreOficina = (codigo: string) => (c.oficinas[codigo] ? `${c.oficinas[codigo]} (${codigo})` : codigo);

  return (
    <div className="space-y-5">
      {!opera && (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          Tu oficina consulta Habilitaciones: ves la configuración pero no la podés cambiar.
        </p>
      )}

      <section className={SECCION} aria-labelledby="t-general">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="t-general" className="font-semibold">
              Oficinas, plazos y decreto
            </h2>
            <p className="mt-1 text-xs text-suave">
              Último cambio: {fechaHora(c.actualizado_en)}
              {c.actualizado_por && ` (${c.actualizado_por})`}
            </p>
          </div>
          {opera && (
            <Accion
              accion={guardarConfiguracion}
              ocultos={{}}
              texto="Modificar configuración"
              titulo="Configuración de Habilitaciones"
              variante="principal"
              textoConfirmar="Guardar"
              ancho="48rem"
            >
              <fieldset className="mt-4">
                <legend className="text-sm font-medium">Oficinas</legend>
                {configura ? (
                  <>
                    <label htmlFor="c-of" className="mt-2 block text-sm">
                      Oficina de Comercio (opera el trámite)
                    </label>
                    <select id="c-of" name="oficina_comercio" defaultValue={c.oficina_comercio} className={CLASE_CAMPO}>
                      <option value="">Ninguna (solo administradores)</option>
                      {Object.entries(c.oficinas).map(([codigo, nombre]) => (
                        <option key={codigo} value={codigo}>
                          {nombre} ({codigo})
                        </option>
                      ))}
                    </select>
                    <p className="mt-3 text-sm">Oficinas que solo consultan</p>
                    <div className="mt-1 grid gap-1 sm:grid-cols-2">
                      {Object.entries(c.oficinas).map(([codigo, nombre]) => (
                        <label key={codigo} className="flex items-center gap-2 text-sm">
                          <input
                            type="checkbox"
                            name="oficinas_consulta"
                            value={codigo}
                            defaultChecked={c.oficinas_consulta.includes(codigo)}
                          />
                          {nombre} ({codigo})
                        </label>
                      ))}
                    </div>
                  </>
                ) : (
                  <>
                    <input type="hidden" name="oficina_comercio" value={c.oficina_comercio} />
                    {c.oficinas_consulta.map((o) => (
                      <input key={o} type="hidden" name="oficinas_consulta" value={o} />
                    ))}
                    <p className="mt-1 text-xs text-suave">Las oficinas las elige un administrador.</p>
                  </>
                )}
              </fieldset>

              <fieldset className="mt-5">
                <legend className="text-sm font-medium">Provisoria y prórroga</legend>
                <div className="grid gap-x-4 sm:grid-cols-3">
                  <div>
                    <label htmlFor="c-prov" className={ETIQUETA}>
                      Días de la provisoria
                    </label>
                    <input id="c-prov" name="provisoria_dias" type="number" min={1} max={365} required defaultValue={p.provisoria_dias} className={CLASE_CAMPO} />
                  </div>
                  <div>
                    <label htmlFor="c-pd" className={ETIQUETA}>
                      Días de cada prórroga
                    </label>
                    <input id="c-pd" name="prorroga_dias" type="number" min={1} max={365} required defaultValue={p.prorroga_dias} className={CLASE_CAMPO} />
                  </div>
                  <div>
                    <label htmlFor="c-mp" className={ETIQUETA}>
                      Prórrogas permitidas
                    </label>
                    <input id="c-mp" name="max_prorrogas" type="number" min={0} max={10} required defaultValue={p.max_prorrogas} className={CLASE_CAMPO} />
                  </div>
                </div>
                <label className="mt-3 flex items-center gap-2 text-sm">
                  <input type="checkbox" name="permite_prorroga" defaultChecked={p.permite_prorroga} /> Se permite prorrogar la
                  provisoria
                </label>
                <label className="mt-2 flex items-start gap-2 text-sm">
                  <input type="checkbox" name="al_vencer_caduca" defaultChecked={p.al_vencer_caduca} className="mt-1" />
                  <span>
                    Al vencer, la provisoria caduca (no se puede prorrogar ni pasar a definitiva: hay que empezar de nuevo).
                    Si no se marca, figura «vencida» y se puede regularizar.
                  </span>
                </label>
              </fieldset>

              <fieldset className="mt-5">
                <legend className="text-sm font-medium">Inspección y definitiva</legend>
                <label className="mt-2 flex items-center gap-2 text-sm">
                  <input type="checkbox" name="inspeccion_obligatoria" defaultChecked={p.inspeccion_obligatoria} /> Hace
                  falta una inspección conforme para la definitiva
                </label>
                <div className="grid gap-x-4 sm:grid-cols-3">
                  <div>
                    <label htmlFor="c-sub" className={ETIQUETA}>
                      Días para subsanar
                    </label>
                    <input id="c-sub" name="dias_subsanar" type="number" min={1} max={365} required defaultValue={p.dias_subsanar} className={CLASE_CAMPO} />
                  </div>
                  <div>
                    <label htmlFor="c-vig" className={ETIQUETA}>
                      Días de vigencia de la definitiva
                    </label>
                    <input
                      id="c-vig"
                      name="definitiva_vigencia_dias"
                      type="number"
                      min={0}
                      max={3650}
                      required
                      defaultValue={p.definitiva_vigencia_dias}
                      className={CLASE_CAMPO}
                    />
                  </div>
                  <div>
                    <label htmlFor="c-av" className={ETIQUETA}>
                      Avisar «por vencer» con (días)
                    </label>
                    <input id="c-av" name="aviso_previo_dias" type="number" min={0} max={90} required defaultValue={p.aviso_previo_dias} className={CLASE_CAMPO} />
                  </div>
                </div>
                <label className="mt-3 flex items-center gap-2 text-sm">
                  <input type="checkbox" name="definitiva_vence" defaultChecked={p.definitiva_vence} /> La definitiva vence
                  (usa los días de vigencia)
                </label>
              </fieldset>

              <fieldset className="mt-5">
                <legend className="text-sm font-medium">Decreto</legend>
                <label htmlFor="c-firm" className={ETIQUETA}>
                  Firmante sugerido
                </label>
                <input id="c-firm" name="firmante" maxLength={200} defaultValue={c.firmante} placeholder="Nombre y cargo" className={CLASE_CAMPO} />
                <label htmlFor="c-plant" className={ETIQUETA}>
                  Texto del decreto
                </label>
                <textarea
                  id="c-plant"
                  name="plantilla_decreto"
                  rows={12}
                  required
                  maxLength={10000}
                  defaultValue={c.plantilla_decreto}
                  className={`${CLASE_CAMPO} font-mono text-sm`}
                />
                <p className="mt-1 text-xs text-suave">
                  Campos que se reemplazan: {c.campos_plantilla.map((x) => `{${x}}`).join(', ')}. Los decretos ya
                  registrados no cambian.
                </p>
              </fieldset>
            </Accion>
          )}
        </div>
        <dl className="mt-4 grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[16rem_1fr]">
          <dt className="text-suave">Oficina de Comercio</dt>
          <dd>{c.oficina_comercio ? nombreOficina(c.oficina_comercio) : 'Ninguna (solo administradores)'}</dd>
          <dt className="text-suave">Solo consultan</dt>
          <dd>{c.oficinas_consulta.length ? c.oficinas_consulta.map(nombreOficina).join(', ') : 'Ninguna'}</dd>
          <dt className="text-suave">Provisoria</dt>
          <dd>
            {p.provisoria_dias} días ·{' '}
            {p.permite_prorroga ? `hasta ${p.max_prorrogas} prórroga(s) de ${p.prorroga_dias} días` : 'sin prórroga'} ·{' '}
            {p.al_vencer_caduca ? 'al vencer caduca' : 'al vencer figura vencida'}
          </dd>
          <dt className="text-suave">Inspección</dt>
          <dd>
            {p.inspeccion_obligatoria ? 'Obligatoria para la definitiva' : 'No obligatoria'} · {p.dias_subsanar} días para
            subsanar
          </dd>
          <dt className="text-suave">Definitiva</dt>
          <dd>{p.definitiva_vence ? `Vence a los ${p.definitiva_vigencia_dias} días` : 'No vence'}</dd>
          <dt className="text-suave">Aviso «por vencer»</dt>
          <dd>{p.aviso_previo_dias} días antes</dd>
          <dt className="text-suave">Firmante sugerido</dt>
          <dd>{c.firmante || 'Sin cargar'}</dd>
        </dl>
        <details className="mt-4">
          <summary className="cursor-pointer text-sm font-medium">
            Ver cómo queda el decreto (versión {c.plantilla_version}, con datos de ejemplo)
          </summary>
          <pre className="mt-2 whitespace-pre-wrap rounded-md bg-fondo p-4 font-serif text-sm">
            {vistaPreviaDecreto(c.plantilla_decreto, EJEMPLO)}
          </pre>
        </details>
      </section>

      <section className={SECCION} aria-labelledby="t-calles">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 id="t-calles" className="font-semibold">
              Calles
            </h2>
            <p className="text-xs text-suave">
              Si la lista tiene calles, en el formulario se elige de la lista. Vacía, la calle se escribe libre.
            </p>
          </div>
          {opera && (
            <div className="flex flex-wrap gap-2">
              <Accion accion={guardarCalle} ocultos={{ calle: '' }} texto="Agregar calle" titulo="Agregar calle" variante="principal" textoConfirmar="Agregar">
                <label htmlFor="n-calle" className={ETIQUETA}>
                  Nombre
                </label>
                <input id="n-calle" name="nombre" required maxLength={200} placeholder="Av. Libertador General San Martín" className={CLASE_CAMPO} />
              </Accion>
              <Accion
                accion={importarCalles}
                ocultos={{}}
                texto="Pegar lista de calles"
                titulo="Pegar una lista de calles"
                descripcion="Una calle por renglón (por ejemplo, copiada de una planilla). Las que ya están no se repiten."
                textoConfirmar="Agregar"
                ancho="40rem"
              >
                <label htmlFor="i-calles" className={ETIQUETA}>
                  Calles
                </label>
                <textarea id="i-calles" name="texto" rows={10} required placeholder={'Av. Libertador\nCalle 5\nRawson'} className={CLASE_CAMPO} />
              </Accion>
            </div>
          )}
        </div>
        {!calles.ok ? (
          <Error mensaje={calles.mensaje} />
        ) : calles.datos.length === 0 ? (
          <p className="mt-3 text-sm text-suave">Todavía no hay calles cargadas.</p>
        ) : (
          <details className="mt-3">
            <summary className="cursor-pointer text-sm">
              {calles.datos.length} calle(s) ({calles.datos.filter((x) => !x.activa).length} inactiva(s))
            </summary>
            <ul className="mt-2 grid gap-1 text-sm sm:grid-cols-2 lg:grid-cols-3">
              {calles.datos.map((x) => (
                <li key={x.id} className="flex items-center justify-between gap-2 rounded-md border border-borde px-2 py-1">
                  <span className={x.activa ? '' : 'text-suave line-through'}>{x.nombre}</span>
                  {opera && (
                    <Accion
                      accion={guardarCalle}
                      ocultos={{ calle: x.id }}
                      texto="Modificar"
                      titulo="Modificar calle"
                      accesible={x.nombre}
                      textoConfirmar="Guardar"
                    >
                      <label htmlFor={`c-${x.id}`} className={ETIQUETA}>
                        Nombre
                      </label>
                      <input id={`c-${x.id}`} name="nombre" required maxLength={200} defaultValue={x.nombre} className={CLASE_CAMPO} />
                      <label className="mt-3 flex items-center gap-2 text-sm">
                        <input type="checkbox" name="activa" defaultChecked={x.activa} /> Activa (aparece en el formulario)
                      </label>
                    </Accion>
                  )}
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <section className={SECCION} aria-labelledby="t-rubros">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 id="t-rubros" className="font-semibold">
              Rubros y sus requisitos
            </h2>
            <p className="text-xs text-suave">
              Los requisitos se muestran al elegir el rubro y en la ficha, para controlar. No bloquean: decide el área.
            </p>
          </div>
          {opera && (
            <Accion accion={guardarRubro} ocultos={{ rubro: '' }} texto="Agregar rubro" titulo="Agregar rubro" variante="principal" textoConfirmar="Agregar">
              <label htmlFor="n-rubro" className={ETIQUETA}>
                Nombre
              </label>
              <input id="n-rubro" name="nombre" required maxLength={120} placeholder="Almacén" className={CLASE_CAMPO} />
            </Accion>
          )}
        </div>
        {!rubros.ok ? (
          <Error mensaje={rubros.mensaje} />
        ) : rubros.datos.length === 0 ? (
          <p className="mt-3 text-sm text-suave">Todavía no hay rubros cargados: en el formulario el rubro se escribe libre.</p>
        ) : (
          <ul className="mt-3 divide-y divide-borde text-sm">
            {rubros.datos.map((r) => (
              <li key={r.id} className="py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className={r.activo ? 'font-medium' : 'text-suave line-through'}>{r.nombre}</span>
                  {opera && (
                    <div className="flex gap-2">
                      <Accion
                        accion={guardarRequisito}
                        ocultos={{ rubro: r.id, requisito: '' }}
                        texto="Agregar requisito"
                        titulo={`Requisito para «${r.nombre}»`}
                        accesible={r.nombre}
                        textoConfirmar="Agregar"
                      >
                        <label htmlFor={`q-${r.id}`} className={ETIQUETA}>
                          Requisito
                        </label>
                        <input id={`q-${r.id}`} name="texto" required maxLength={300} placeholder="Libreta sanitaria del personal" className={CLASE_CAMPO} />
                      </Accion>
                      <Accion
                        accion={guardarRubro}
                        ocultos={{ rubro: r.id }}
                        texto="Modificar"
                        titulo="Modificar rubro"
                        accesible={r.nombre}
                        textoConfirmar="Guardar"
                      >
                        <label htmlFor={`r-${r.id}`} className={ETIQUETA}>
                          Nombre
                        </label>
                        <input id={`r-${r.id}`} name="nombre" required maxLength={120} defaultValue={r.nombre} className={CLASE_CAMPO} />
                        <label className="mt-3 flex items-center gap-2 text-sm">
                          <input type="checkbox" name="activo" defaultChecked={r.activo} /> Activo (aparece en el formulario)
                        </label>
                      </Accion>
                    </div>
                  )}
                </div>
                {r.requisitos.length > 0 && (
                  <ul className="mt-1 space-y-1 pl-4">
                    {r.requisitos.map((q) => (
                      <li key={q.id} className="flex flex-wrap items-center justify-between gap-2">
                        <span className={q.activo ? '' : 'text-suave line-through'}>• {q.texto}</span>
                        {opera && (
                          <Accion
                            accion={guardarRequisito}
                            ocultos={{ rubro: r.id, requisito: q.id }}
                            texto="Modificar"
                            titulo="Modificar requisito"
                            accesible={q.texto}
                            textoConfirmar="Guardar"
                          >
                            <label htmlFor={`qq-${q.id}`} className={ETIQUETA}>
                              Requisito
                            </label>
                            <input id={`qq-${q.id}`} name="texto" required maxLength={300} defaultValue={q.texto} className={CLASE_CAMPO} />
                            <label className="mt-3 flex items-center gap-2 text-sm">
                              <input type="checkbox" name="activo" defaultChecked={q.activo} /> Activo
                            </label>
                          </Accion>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className={SECCION} aria-labelledby="t-docs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 id="t-docs" className="font-semibold">
              Papeles que se piden
            </h2>
            <p className="text-xs text-suave">Los obligatorios se exigen en el formulario público. Se desactivan, no se borran.</p>
          </div>
          {opera && (
            <Accion accion={guardarDocumento} ocultos={{ documento: '' }} texto="Agregar papel" titulo="Agregar papel" variante="principal" textoConfirmar="Agregar">
              <CamposDocumento />
            </Accion>
          )}
        </div>
        {!documentos.ok ? (
          <Error mensaje={documentos.mensaje} />
        ) : (
          <ul className="mt-3 divide-y divide-borde text-sm">
            {documentos.datos.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div>
                  <p className={d.activo ? 'font-medium' : 'text-suave line-through'}>
                    {d.nombre} <span className="font-normal text-suave">({d.obligatorio ? 'obligatorio' : 'opcional'})</span>
                  </p>
                  {d.descripcion && <p className="text-xs text-suave">{d.descripcion}</p>}
                </div>
                {opera && (
                  <Accion
                    accion={guardarDocumento}
                    ocultos={{ documento: d.id }}
                    texto="Modificar"
                    titulo="Modificar papel"
                    accesible={d.nombre}
                    textoConfirmar="Guardar"
                  >
                    <CamposDocumento d={d} />
                  </Accion>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function CamposDocumento({ d }: { d?: DocumentoHabilitacionApi }) {
  const sufijo = d?.id ?? 'nuevo';
  return (
    <>
      <label htmlFor={`dn-${sufijo}`} className={ETIQUETA}>
        Nombre
      </label>
      <input id={`dn-${sufijo}`} name="nombre" required maxLength={200} defaultValue={d?.nombre} placeholder="Habilitación de bomberos" className={CLASE_CAMPO} />
      <label htmlFor={`dd-${sufijo}`} className={ETIQUETA}>
        Aclaración <span className="font-normal text-suave">(opcional)</span>
      </label>
      <input id={`dd-${sufijo}`} name="descripcion" maxLength={300} defaultValue={d?.descripcion} className={CLASE_CAMPO} />
      <label htmlFor={`do-${sufijo}`} className={ETIQUETA}>
        Orden en el formulario
      </label>
      <input id={`do-${sufijo}`} name="orden" type="number" min={0} max={999} defaultValue={d?.orden ?? 0} className={CLASE_CAMPO} />
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" name="obligatorio" defaultChecked={d?.obligatorio} /> Obligatorio
      </label>
      {d && (
        <label className="mt-2 flex items-center gap-2 text-sm">
          <input type="checkbox" name="activo" defaultChecked={d.activo} /> Activo (se pide en el formulario)
        </label>
      )}
    </>
  );
}
