import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import type { FichaApi, FilaPadronApi, OpcionesFlotaApi, UnidadApi } from '@/lib/flota';
import {
  CAMPOS_UNIDAD,
  CLASE_SEMAFORO,
  ETIQUETA_CRITICIDAD,
  ETIQUETA_DOCUMENTO,
  ETIQUETA_ESTADO_DOCUMENTO,
  ETIQUETA_ESTADO_PEDIDO,
  ETIQUETA_ESTADO_UNIDAD,
  ETIQUETA_FOTO,
  ETIQUETA_MEDIDOR,
  ETIQUETA_ORIGEN,
  ETIQUETA_PRIORIDAD,
  ETIQUETA_SEMAFORO,
  lecturaTexto,
  nombreUnidad,
  valorCampo,
} from '@/lib/flota';

import { Accion } from '../../presupuesto/Accion';
import {
  agregarDocumento,
  agregarFoto,
  agregarLectura,
  asignarChofer,
  asignarPadre,
  cambiarEstado,
  corregirUnidad,
  crearPedido,
  quitarChofer,
} from '../acciones';
import { accesoFlota, leer } from '../datos';

export const metadata: Metadata = { title: 'Ficha de la unidad · Flota' };

const ETIQUETA = 'mt-4 block text-sm font-medium';
const OPCIONAL = <span className="font-normal text-suave">(opcional)</span>;
const SECCION = 'rounded-lg border border-borde bg-white p-4';

export default async function FichaUnidad({ params }: { params: Promise<{ id: string }> }) {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const [ficha, opciones] = await Promise.all([
    leer<FichaApi>(`/api/v1/flota/unidades/${encodeURIComponent(id)}`, 'No pudimos cargar la unidad.'),
    leer<OpcionesFlotaApi>('/api/v1/flota/opciones', 'No pudimos cargar las opciones.'),
  ]);
  if (!ficha.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {ficha.mensaje}{' '}
        <Link href="/flota" className="underline">
          Volver al padrón
        </Link>
      </p>
    );
  }
  const f = ficha.datos;
  const u = f.unidad;
  const opera = acceso.datos.opera;
  const op = opciones.ok ? opciones.datos : null;
  const ocultos = { unidad: u.id };
  const nombre = nombreUnidad(u);
  const vigentes = f.asignaciones.filter((a) => !a.hasta);

  return (
    <div className="space-y-5">
      <header className={`${SECCION} flex flex-wrap items-start gap-4`}>
        {u.foto_principal_id && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={`/flota/evidencias/${u.foto_principal_id}`}
            alt={`Foto de ${nombre}`}
            className="h-28 w-40 rounded-md border border-borde object-cover"
          />
        )}
        <div className="min-w-0 flex-1">
          <h2 className="text-xl font-semibold">{u.dominio_visible || u.nro_chasis || 'Unidad sin patente'}</h2>
          <p className="text-sm text-suave">
            {u.codigo ?? 'Sin confirmar (borrador)'} · {u.tipo_nombre}
            {u.sede && ` · ${u.sede}`}
          </p>
          <div className="mt-2 flex flex-wrap gap-2 text-xs">
            <span className="rounded-full border border-borde bg-fondo px-2 py-0.5">
              {ETIQUETA_ESTADO_UNIDAD[u.estado] ?? u.estado}
            </span>
            <span className={`rounded-full border px-2 py-0.5 ${CLASE_SEMAFORO[f.semaforo]}`}>
              {ETIQUETA_SEMAFORO[f.semaforo]}
            </span>
            {f.no_debe_salir.length > 0 && (
              <span className="rounded-full border border-error/30 bg-red-50 px-2 py-0.5 font-medium text-error">
                No debe salir: {f.no_debe_salir.map((d) => ETIQUETA_DOCUMENTO[d] ?? d).join(', ')} vencido
              </span>
            )}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href={`/flota/qr?ids=${u.id}`} className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm">
            Imprimir QR
          </Link>
          {opera && u.estado !== 'BORRADOR' && (
            <Accion
              accion={cambiarEstado}
              ocultos={ocultos}
              texto="Cambiar estado"
              titulo={`Cambiar el estado de ${nombre}`}
              observacion="obligatoria"
              etiquetaObservacion="Motivo"
              textoConfirmar="Guardar"
            >
              <label htmlFor="f-estado" className={ETIQUETA}>
                Nuevo estado
              </label>
              <select id="f-estado" name="estado" required className={CLASE_CAMPO} defaultValue="">
                <option value="" disabled>
                  Elegí
                </option>
                {['ACTIVA', 'INOPERATIVA', 'BAJA']
                  .filter((e) => e !== u.estado)
                  .map((e) => (
                    <option key={e} value={e}>
                      {ETIQUETA_ESTADO_UNIDAD[e]}
                    </option>
                  ))}
              </select>
              <p className="mt-1 text-xs text-suave">
                Una unidad dada de baja deja de mostrarse en la página pública de su QR.
              </p>
            </Accion>
          )}
        </div>
      </header>
      {u.estado === 'BORRADOR' && (
        <p className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          Es un borrador: revisá los datos y confirmalo en{' '}
          <Link href="/flota/borradores" className="underline">
            Borradores
          </Link>{' '}
          para darle su código interno.
        </p>
      )}

      <section aria-labelledby="t-datos" className={SECCION}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="t-datos" className="font-semibold">
            Datos
          </h3>
          {opera && op && <Corregir unidad={u} opciones={op} />}
        </div>
        <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {CAMPOS_UNIDAD.map(({ campo, etiqueta }) => {
            const p = f.procedencias[campo];
            return (
              <div key={campo}>
                <dt className="text-suave">{etiqueta}</dt>
                <dd>
                  {valorCampo(u, campo) || '—'}
                  {p && (
                    <span className="ml-1 text-xs text-suave">
                      ({ETIQUETA_ORIGEN[p.origen] ?? p.origen}
                      {p.confirmado ? ', confirmado' : ''})
                    </span>
                  )}
                </dd>
              </div>
            );
          })}
          <div>
            <dt className="text-suave">Cuelga de</dt>
            <dd>
              {f.padre ? (
                <Link href={`/flota/${f.padre.id}`} className="underline">
                  {nombreUnidad(f.padre)}
                </Link>
              ) : (
                '—'
              )}
              {f.hijos.length > 0 && (
                <span className="block text-xs text-suave">
                  De esta cuelgan:{' '}
                  {f.hijos.map((h, i) => (
                    <span key={h.id}>
                      {i > 0 && ', '}
                      <Link href={`/flota/${h.id}`} className="underline">
                        {nombreUnidad(h)}
                      </Link>
                    </span>
                  ))}
                </span>
              )}
            </dd>
          </div>
          <div>
            <dt className="text-suave">Dirección del QR</dt>
            <dd className="break-all text-xs">{f.url_qr}</dd>
          </div>
        </dl>
        {opera && <Padre unidad={u} />}
      </section>

      <section aria-labelledby="t-docs" className={SECCION}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="t-docs" className="font-semibold">
            Documentos y vencimientos
          </h3>
          {opera && (
            <Accion accion={agregarDocumento} ocultos={ocultos} texto="Cargar documento" titulo="Cargar documento" variante="principal" textoConfirmar="Guardar">
              <label htmlFor="d-tipo" className={ETIQUETA}>
                Documento
              </label>
              <select id="d-tipo" name="tipo" required className={CLASE_CAMPO} defaultValue="">
                <option value="" disabled>
                  Elegí
                </option>
                {Object.entries(ETIQUETA_DOCUMENTO).map(([v, t]) => (
                  <option key={v} value={v}>
                    {t}
                  </option>
                ))}
              </select>
              <label htmlFor="d-vence" className={ETIQUETA}>
                Vence el {OPCIONAL}
              </label>
              <input id="d-vence" name="fecha_vencimiento" type="date" className={CLASE_CAMPO} />
              <label htmlFor="d-emisor" className={ETIQUETA}>
                Emisor {OPCIONAL}
              </label>
              <input id="d-emisor" name="emisor" maxLength={120} placeholder="Ej.: la aseguradora o el taller de VTV" className={CLASE_CAMPO} />
              <label htmlFor="d-ref" className={ETIQUETA}>
                Número o referencia {OPCIONAL}
              </label>
              <input id="d-ref" name="referencia" maxLength={120} placeholder="Ej.: n.º de póliza" className={CLASE_CAMPO} />
              <label htmlFor="d-arch" className={ETIQUETA}>
                Foto o PDF {OPCIONAL}
              </label>
              <input id="d-arch" name="archivo" type="file" accept="image/jpeg,image/png,image/webp,application/pdf" className="mt-1 block w-full text-sm" />
              <p className="mt-2 text-xs text-suave">
                El documento nuevo no borra el anterior: manda el de vencimiento más lejano.
              </p>
            </Accion>
          )}
        </div>
        {f.documentos.length === 0 ? (
          <p className="mt-3 text-sm text-suave">Sin documentos cargados.</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Documentos de la unidad</caption>
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">Documento</th>
                  <th scope="col" className="px-3 py-2">Vence</th>
                  <th scope="col" className="px-3 py-2">Estado</th>
                  <th scope="col" className="px-3 py-2">Emisor / referencia</th>
                  <th scope="col" className="px-3 py-2">Archivo</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {f.documentos.map((d) => (
                  <tr key={d.id} className={d.vigente ? '' : 'text-suave'}>
                    <td className="px-3 py-2">
                      {d.tipo_nombre}
                      {!d.vigente && <span className="block text-xs">Reemplazado por uno más nuevo</span>}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">{fechaCalendario(d.fecha_vencimiento) || 'Sin fecha'}</td>
                    <td className="px-3 py-2">{ETIQUETA_ESTADO_DOCUMENTO[d.estado] ?? d.estado}</td>
                    <td className="px-3 py-2">
                      {[d.emisor, d.referencia].filter(Boolean).join(' · ') || '—'}
                      <span className="block text-xs text-suave">{ETIQUETA_ORIGEN[d.origen] ?? d.origen}</span>
                    </td>
                    <td className="px-3 py-2">
                      {d.evidencia_id ? (
                        <a href={`/flota/evidencias/${d.evidencia_id}`} target="_blank" rel="noreferrer" className="underline">
                          Ver
                        </a>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-labelledby="t-lecturas" className={SECCION}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 id="t-lecturas" className="font-semibold">
              Lecturas del medidor
            </h3>
            {opera && (
              <Accion accion={agregarLectura} ocultos={ocultos} texto="Registrar lectura" titulo="Registrar lectura" textoConfirmar="Guardar">
                <label htmlFor="l-valor" className={ETIQUETA}>
                  {ETIQUETA_MEDIDOR[u.tipo_medidor] ?? 'Lectura'}
                </label>
                <input id="l-valor" name="valor" required inputMode="numeric" pattern="[0-9.]+" placeholder="Ej.: 121000" className={CLASE_CAMPO} />
                <label htmlFor="l-foto" className={ETIQUETA}>
                  Foto del tablero {OPCIONAL}
                </label>
                <input id="l-foto" name="foto" type="file" accept="image/jpeg,image/png,image/webp" capture="environment" className="mt-1 block w-full text-sm" />
              </Accion>
            )}
          </div>
          {f.lecturas.length === 0 ? (
            <p className="mt-3 text-sm text-suave">Sin lecturas.</p>
          ) : (
            <ul className="mt-3 divide-y divide-borde text-sm">
              {f.lecturas.slice(0, 10).map((l) => (
                <li key={l.id} className="flex justify-between gap-3 py-1.5">
                  <span>{lecturaTexto(l.valor, l.medidor)}</span>
                  <span className="text-xs text-suave">
                    {fechaHora(l.fecha)} · {l.registrado_por}
                    {l.evidencia_id && (
                      <>
                        {' · '}
                        <a href={`/flota/evidencias/${l.evidencia_id}`} target="_blank" rel="noreferrer" className="underline">
                          foto
                        </a>
                      </>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="t-choferes" className={SECCION}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 id="t-choferes" className="font-semibold">
              Choferes
            </h3>
            {opera && (
              <Accion accion={asignarChofer} ocultos={ocultos} texto="Asignar chofer" titulo="Asignar chofer" textoConfirmar="Guardar">
                <label htmlFor="c-nombre" className={ETIQUETA}>
                  Nombre y apellido
                </label>
                <input id="c-nombre" name="nombre" required maxLength={120} className={CLASE_CAMPO} />
                <label htmlFor="c-tel" className={ETIQUETA}>
                  Teléfono (con característica)
                </label>
                <input id="c-tel" name="telefono" required inputMode="tel" placeholder="Ej.: 264 555 1234" className={CLASE_CAMPO} />
              </Accion>
            )}
          </div>
          {f.asignaciones.length === 0 ? (
            <p className="mt-3 text-sm text-suave">Sin choferes asignados.</p>
          ) : (
            <ul className="mt-3 divide-y divide-borde text-sm">
              {f.asignaciones.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                  <span>
                    {a.nombre} <span className="text-xs text-suave">· {a.telefono}</span>
                    <span className="block text-xs text-suave">
                      Desde el {fechaCalendario(a.desde)}
                      {a.hasta && ` hasta el ${fechaCalendario(a.hasta)}`}
                    </span>
                  </span>
                  {opera && !a.hasta && (
                    <Accion
                      accion={quitarChofer}
                      ocultos={{ ...ocultos, asignacion: a.id }}
                      texto="Quitar"
                      titulo={`Quitar a ${a.nombre}`}
                      descripcion="La asignación se cierra con la fecha de hoy y queda en el historial."
                      variante="peligro"
                    />
                  )}
                </li>
              ))}
            </ul>
          )}
          {vigentes.length === 0 && f.asignaciones.length > 0 && (
            <p className="mt-2 text-xs text-suave">Hoy no tiene chofer asignado.</p>
          )}
        </section>
      </div>

      <section aria-labelledby="t-pedidos" className={SECCION}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="t-pedidos" className="font-semibold">
            Pedidos de mantenimiento
          </h3>
          {opera && (
            <Accion accion={crearPedido} ocultos={ocultos} texto="Nuevo pedido" titulo="Nuevo pedido de mantenimiento" textoConfirmar="Guardar">
              <label htmlFor="p-desc" className={ETIQUETA}>
                ¿Qué le pasa?
              </label>
              <textarea id="p-desc" name="descripcion" required minLength={5} maxLength={2000} rows={3} placeholder="Ej.: pierde aceite por el cárter" className={CLASE_CAMPO} />
              <label htmlFor="p-quien" className={ETIQUETA}>
                Lo informó {OPCIONAL}
              </label>
              <input id="p-quien" name="reportado_por" maxLength={120} placeholder="Ej.: el chofer Juan Pérez" className={CLASE_CAMPO} />
              <label htmlFor="p-prio" className={ETIQUETA}>
                Prioridad
              </label>
              <select id="p-prio" name="prioridad" className={CLASE_CAMPO} defaultValue="">
                <option value="">Según la criticidad de la unidad ({ETIQUETA_CRITICIDAD[u.criticidad]})</option>
                {Object.entries(ETIQUETA_PRIORIDAD).map(([v, t]) => (
                  <option key={v} value={v}>
                    {t}
                  </option>
                ))}
              </select>
              <label htmlFor="p-foto" className={ETIQUETA}>
                Foto {OPCIONAL}
              </label>
              <input id="p-foto" name="foto" type="file" accept="image/jpeg,image/png,image/webp" capture="environment" className="mt-1 block w-full text-sm" />
            </Accion>
          )}
        </div>
        {f.pedidos.length === 0 ? (
          <p className="mt-3 text-sm text-suave">Sin pedidos.</p>
        ) : (
          <ul className="mt-3 divide-y divide-borde text-sm">
            {f.pedidos.map((p) => (
              <li key={p.id} className="py-2">
                <span className="font-medium">{p.numero}</span> · {ETIQUETA_ESTADO_PEDIDO[p.estado] ?? p.estado} · prioridad{' '}
                {(ETIQUETA_PRIORIDAD[p.prioridad] ?? p.prioridad).toLowerCase()}
                <span className="block">{p.descripcion}</span>
                <span className="block text-xs text-suave">
                  {fechaHora(p.creado_en)} · {p.reportado_por}
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-xs text-suave">
          Todos los pedidos están en{' '}
          <Link href="/flota/pedidos" className="underline">
            Pedidos de mantenimiento
          </Link>
          .
        </p>
      </section>

      <section aria-labelledby="t-fotos" className={SECCION}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="t-fotos" className="font-semibold">
            Fotos y archivos
          </h3>
          {opera && (
            <Accion accion={agregarFoto} ocultos={ocultos} texto="Agregar foto" titulo="Agregar foto" textoConfirmar="Guardar">
              <label htmlFor="fo-tipo" className={ETIQUETA}>
                Qué muestra
              </label>
              <select id="fo-tipo" name="tipo" className={CLASE_CAMPO} defaultValue="GENERAL">
                {['GENERAL', 'PATENTE', 'CEDULA', 'TABLERO', 'FALLA'].map((t) => (
                  <option key={t} value={t}>
                    {ETIQUETA_FOTO[t]}
                  </option>
                ))}
              </select>
              <label htmlFor="fo-foto" className={ETIQUETA}>
                Foto
              </label>
              <input id="fo-foto" name="foto" type="file" required accept="image/jpeg,image/png,image/webp" capture="environment" className="mt-1 block w-full text-sm" />
              <label className="mt-4 flex items-center gap-2 text-sm">
                <input type="checkbox" name="principal" /> Usarla como foto principal
              </label>
            </Accion>
          )}
        </div>
        {f.evidencias.length === 0 ? (
          <p className="mt-3 text-sm text-suave">Sin fotos.</p>
        ) : (
          <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {f.evidencias.map((e) => (
              <li key={e.id} className="text-xs">
                <a href={`/flota/evidencias/${e.id}`} target="_blank" rel="noreferrer">
                  {e.content_type.startsWith('image/') ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={`/flota/evidencias/${e.id}`} alt={`Foto: ${ETIQUETA_FOTO[e.tipo] ?? e.tipo}`} loading="lazy" className="h-24 w-full rounded-md border border-borde object-cover" />
                  ) : (
                    <span className="flex h-24 items-center justify-center rounded-md border border-borde bg-fondo">PDF</span>
                  )}
                </a>
                <span className="mt-1 block text-suave">
                  {ETIQUETA_FOTO[e.tipo] ?? e.tipo} · {fechaHora(e.fecha)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="t-legajo" className={SECCION}>
        <h3 id="t-legajo" className="font-semibold">
          Legajo
        </h3>
        <p className="mt-1 text-xs text-suave">Todo lo que le pasó a la unidad, del más nuevo al más viejo. No se modifica.</p>
        <ol className="mt-3 space-y-2 text-sm">
          {f.legajo.map((l) => (
            <li key={l.id} className="border-l-2 border-borde pl-3">
              <span className="block">{l.detalle}</span>
              <span className="text-xs text-suave">
                {fechaHora(l.fecha)} · {l.por}
              </span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

function Corregir({ unidad, opciones }: { unidad: UnidadApi; opciones: OpcionesFlotaApi }) {
  const originales: Record<string, string> = {};
  for (const { campo } of CAMPOS_UNIDAD) {
    const v = unidad[campo];
    originales[campo] = v === null || v === undefined ? '' : String(v);
  }
  const lista = (campo: string, valores: [string, string][]) => (
    <select id={`u-${campo}`} name={`campo_${campo}`} defaultValue={originales[campo]} className={CLASE_CAMPO}>
      {!valores.some(([v]) => v === originales[campo]) && <option value={originales[campo]}>{originales[campo] || '—'}</option>}
      {valores.map(([v, t]) => (
        <option key={v} value={v}>
          {t}
        </option>
      ))}
    </select>
  );
  return (
    <Accion
      accion={corregirUnidad}
      ocultos={{ unidad: unidad.id, originales: JSON.stringify(originales) }}
      texto="Corregir datos"
      titulo="Corregir datos de la unidad"
      descripcion="Lo que corrijas queda confirmado a mano: ninguna planilla ni la póliza lo vuelve a cambiar."
      textoConfirmar="Guardar"
      ancho="44rem"
    >
      <div className="grid gap-x-4 sm:grid-cols-2">
        {CAMPOS_UNIDAD.map(({ campo, etiqueta }) => (
          <div key={campo}>
            <label htmlFor={`u-${campo}`} className={ETIQUETA}>
              {etiqueta}
            </label>
            {campo === 'tipo' ? (
              lista('tipo', opciones.tipos.map((t) => [t.codigo, t.nombre]))
            ) : campo === 'sede' ? (
              lista('sede', [['', 'Sin sede'], ...opciones.sedes.map((s): [string, string] => [s, s])])
            ) : campo === 'area_asignada' ? (
              lista('area_asignada', [['', 'Sin área'], ...opciones.areas.map((s): [string, string] => [s, s])])
            ) : campo === 'criticidad' ? (
              lista('criticidad', Object.entries(ETIQUETA_CRITICIDAD))
            ) : campo === 'tipo_medidor' ? (
              lista('tipo_medidor', Object.entries(ETIQUETA_MEDIDOR))
            ) : (
              <input
                id={`u-${campo}`}
                name={`campo_${campo}`}
                defaultValue={originales[campo]}
                type={campo === 'anio' ? 'number' : 'text'}
                maxLength={120}
                className={CLASE_CAMPO}
              />
            )}
          </div>
        ))}
      </div>
    </Accion>
  );
}

async function Padre({ unidad }: { unidad: UnidadApi }) {
  const lista = await leer<FilaPadronApi[]>('/api/v1/flota/unidades', 'No pudimos cargar el padrón.');
  const otras = lista.ok ? lista.datos.map((x) => x.unidad).filter((x) => x.id !== unidad.id) : [];
  return (
    <div className="mt-3">
      <Accion
        accion={asignarPadre}
        ocultos={{ unidad: unidad.id }}
        texto="Cambiar de qué unidad cuelga"
        titulo="¿De qué unidad cuelga?"
        descripcion="Por ejemplo, un acoplado cuelga del camión que lo lleva."
        textoConfirmar="Guardar"
      >
        <label htmlFor="pa-id" className={ETIQUETA}>
          Unidad
        </label>
        <select id="pa-id" name="padre_id" defaultValue={unidad.padre_id ?? ''} className={CLASE_CAMPO}>
          <option value="">No cuelga de ninguna</option>
          {otras.map((o) => (
            <option key={o.id} value={o.id}>
              {nombreUnidad(o)} ({o.tipo_nombre})
            </option>
          ))}
        </select>
      </Accion>
    </div>
  );
}
