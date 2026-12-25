import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoArchivo } from '@/components/CampoArchivo';
import { Dictado } from '@/components/Dictado';
import { CLASE_CAMPO } from '@/lib/clases';
import { API_COMERCIO, type FichaPadronApi, type OpcionesPadronApi, textoDeFicha } from '@/lib/comercio';
import { fechaHora } from '@/lib/fechas';

import { accesoHabilitaciones, leer } from '../../../habilitaciones/datos';
import { Accion } from '../../../presupuesto/Accion';
import { CAJA, Vacio } from '../../../rentas/contribuyentes/Listas';
import { Pestanas, elegida } from '../../../rentas/contribuyentes/Pestanas';
import { Problema } from '../../../rentas/contribuyentes/Problema';
import { Ubicacion } from '../../../rentas/contribuyentes/Ubicacion';
import { agregarFoto, anotarComercio, editarComercio, quitarFoto } from '../../acciones';
import { Copiar } from '../../Copiar';
import { PorPaginas } from '@/components/PorPaginas';
import { VistaPrevia } from '@/components/VistaPrevia';
import { Etiquetas } from '../ListaPadron';

export const metadata: Metadata = { title: 'Comercio del padrón · Comercio' };

const LARGO: Record<string, number> = { cuit: 13, rubro: 120, localidad: 80, telefono: 40, whatsapp: 40 };
const ENLACES = new Set(['web', 'instagram', 'facebook']);

function Seccion({ id, titulo, accion, children }: { id: string; titulo: string; accion?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className={CAJA}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 id={id} className="font-semibold">
          {titulo}
        </h3>
        {accion}
      </div>
      {children}
    </section>
  );
}

function Valor({ campo, valor }: { campo: string; valor: string }) {
  if (ENLACES.has(campo) && /^https?:\/\//i.test(valor)) {
    return (
      <a href={valor} target="_blank" rel="noopener noreferrer" className="break-all text-marca-700 underline">
        {valor}
      </a>
    );
  }
  return <>{valor || '—'}</>;
}

export default async function FichaPadron({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string | string[] }>;
}) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const { opera } = acceso.datos;
  const [r, opciones] = await Promise.all([
    leer<FichaPadronApi>(`${API_COMERCIO}/padron/${encodeURIComponent(id)}`, 'No pudimos cargar el comercio.'),
    leer<OpcionesPadronApi>(`${API_COMERCIO}/padron/opciones`, 'No pudimos cargar los rubros.'),
  ]);
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const f = r.datos;
  const ocultos = { comercio: f.fila.id };
  const listas: Record<string, string[]> = opciones.ok
    ? { rubro: opciones.datos.rubros, localidad: opciones.datos.localidades }
    : {};

  const pestanas = [
    { clave: 'datos', titulo: 'Datos' },
    { clave: 'notas', titulo: 'Notas', cantidad: f.notas.length },
    { clave: 'fotos', titulo: 'Fotos', cantidad: f.fotos.length },
    {
      clave: 'tramites',
      titulo: 'Trámites y visitas',
      cantidad: f.solicitudes.length + f.habilitaciones.length + f.visitas.length,
    },
    { clave: 'historial', titulo: 'Historial', cantidad: f.cambios.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);

  return (
    <div className="space-y-5 text-sm">
      <Link href="/comercio/padron" className="text-marca-700 underline">
        ← Volver al padrón
      </Link>
      <section className={CAJA}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <h2 className="text-xl font-semibold">{f.fila.nombre}</h2>
            <p className="text-suave">
              {[f.fila.domicilio, f.fila.localidad].filter(Boolean).join(', ')}
              {f.fila.inscripcion && ` · Inscripción ${f.fila.inscripcion}`}
            </p>
            <Etiquetas c={f.fila} />
          </div>
          <div className="flex flex-wrap gap-2">
            <Copiar texto={textoDeFicha(f)} etiqueta="Copiar datos" />
            {opera && (
              <Accion
                accion={editarComercio}
                ocultos={{ ...ocultos, version: String(f.version) }}
                texto="Modificar"
                titulo="Modificar el comercio"
                variante="principal"
                textoConfirmar="Guardar"
                ancho="48rem"
              >
                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  {f.campos.map((c) => (
                    <div key={c.campo}>
                      <label htmlFor={`e-${c.campo}`} className="text-sm font-medium">
                        {c.etiqueta}
                      </label>
                      <input
                        id={`e-${c.campo}`}
                        name={`dato:${c.campo}`}
                        defaultValue={c.valor}
                        maxLength={LARGO[c.campo] ?? (c.campo.startsWith('nombre') || c.campo === 'razon_social' ? 200 : 300)}
                        list={listas[c.campo] ? `l-${c.campo}` : undefined}
                        autoComplete="off"
                        className={CLASE_CAMPO}
                      />
                      {listas[c.campo] && (
                        <datalist id={`l-${c.campo}`}>
                          {listas[c.campo]!.map((x) => (
                            <option key={x} value={x} />
                          ))}
                        </datalist>
                      )}
                    </div>
                  ))}
                  <Ubicacion
                    valor={{ latitud: f.lat === null ? null : String(f.lat), longitud: f.lon === null ? null : String(f.lon) }}
                  />
                </div>
              </Accion>
            )}
          </div>
        </div>
      </section>
      <Pestanas base={`/comercio/padron/${f.fila.id}`} pestanas={pestanas} actual={ver} />

      {ver === 'datos' && (
        <section aria-label="Datos" className={CAJA}>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 lg:grid-cols-3">
            {f.campos.map((c) => (
              <div key={c.campo} className="min-w-0">
                <dt className="text-suave">{c.etiqueta}</dt>
                <dd className="break-words">
                  <Valor campo={c.campo} valor={c.valor} />
                  {c.valor && c.fuente && <span className="block text-xs text-suave">Fuente: {c.fuente}</span>}
                </dd>
              </div>
            ))}
            <div>
              <dt className="text-suave">Nomenclatura</dt>
              <dd>{f.nomenclatura || '—'}</dd>
            </div>
            <div>
              <dt className="text-suave">Ubicación</dt>
              <dd>{f.lat === null || f.lon === null ? '—' : `${f.lat}, ${f.lon}`}</dd>
            </div>
          </dl>
        </section>
      )}

      {ver === 'notas' && (
        <Seccion
          id="t-notas"
          titulo="Notas"
          accion={
            opera && (
              <Accion accion={anotarComercio} ocultos={ocultos} texto="Agregar nota" titulo="Agregar una nota" textoConfirmar="Guardar">
                <label htmlFor="n-texto" className="mt-4 block text-sm font-medium">
                  Nota
                </label>
                <textarea id="n-texto" name="texto" required maxLength={4000} rows={5} className={CLASE_CAMPO} />
                <Dictado campo="n-texto" etiqueta="la nota" />
              </Accion>
            )
          }
        >
          {f.notas.length === 0 ? (
            <Vacio>No hay notas.</Vacio>
          ) : (
            <PorPaginas
              className="space-y-3"
              renglones={f.notas.map((n, i) => (
                <li key={i} className="border-l-2 border-borde pl-3">
                  <p className="break-words whitespace-pre-line">{n.detalle}</p>
                  <p className="text-xs text-suave">
                    {n.por}, {fechaHora(n.fecha)}
                  </p>
                </li>
              ))}
            />
          )}
        </Seccion>
      )}

      {ver === 'fotos' && (
        <Seccion
          id="t-fotos"
          titulo="Fotos"
          accion={
            opera && (
              <Accion accion={agregarFoto} ocultos={ocultos} texto="Agregar foto" titulo="Agregar una foto" textoConfirmar="Guardar">
                <label htmlFor="f-foto" className="mt-4 block text-sm font-medium">
                  Foto <span className="font-normal text-suave">(JPG, PNG o WebP, hasta 6 MB)</span>
                </label>
                <CampoArchivo id="f-foto" name="foto" accept="image/jpeg,image/png,image/webp" required />
              </Accion>
            )
          }
        >
          {f.fotos.length === 0 ? (
            <Vacio>No hay fotos.</Vacio>
          ) : (
            <PorPaginas
              porPagina={6}
              className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
              renglones={f.fotos.map((x, i) => (
                <li key={x.id}>
                  <VistaPrevia
                    href={`/comercio/fotos/${x.id}`}
                    titulo={`Foto ${i + 1} de ${f.fila.nombre}`}
                    detalle={`${x.por}, ${fechaHora(x.fecha)}`}
                    className="block w-full"
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element -- sale de la API con permiso, sin copia intermedia */}
                    <img
                      src={`/comercio/fotos/${x.id}`}
                      alt={`Foto ${i + 1} de ${f.fila.nombre}`}
                      loading="lazy"
                      className="h-48 w-full rounded-md border border-borde object-cover"
                    />
                  </VistaPrevia>
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <p className="text-xs text-suave">
                      {x.por}, {fechaHora(x.fecha)}
                    </p>
                    {opera && (
                      <Accion
                        accion={quitarFoto}
                        ocultos={{ ...ocultos, foto: x.id }}
                        texto="Quitar"
                        titulo="Quitar la foto"
                        descripcion="La foto deja de verse en la ficha."
                        variante="peligro"
                        accesible={`foto ${i + 1}`}
                      />
                    )}
                  </div>
                </li>
              ))}
            />
          )}
        </Seccion>
      )}

      {ver === 'tramites' && (
        <Seccion id="t-tramites" titulo="Trámites y visitas">
          {f.solicitudes.length + f.habilitaciones.length + f.visitas.length === 0 ? (
            <Vacio>No tiene trámites ni visitas.</Vacio>
          ) : (
            <PorPaginas
              className="divide-y divide-borde"
              renglones={[
                ...f.habilitaciones.map((h) => (
                  <Renglon key={h.id} ruta={`/habilitaciones/${h.id}`} nombre={`Habilitación ${h.codigo}`} detalle={h.estado} fecha={h.fecha} />
                )),
                ...f.solicitudes.map((s) => (
                  <Renglon
                    key={s.id}
                    ruta={`/habilitaciones/solicitudes/${s.id}`}
                    nombre={`Solicitud ${s.codigo}`}
                    detalle={s.estado}
                    fecha={s.fecha}
                  />
                )),
                ...f.visitas.map((v) => (
                  <Renglon
                    key={v.id}
                    ruta={`/comercio/inspecciones/visitas/${v.id}`}
                    nombre={`Visita de ${v.inspector}`}
                    detalle={v.firma}
                    fecha={v.fecha}
                  />
                )),
              ]}
            />
          )}
        </Seccion>
      )}

      {ver === 'historial' && (
        <Seccion id="t-cambios" titulo="Historial">
          {f.cambios.length === 0 ? (
            <Vacio>No tiene cambios.</Vacio>
          ) : (
            <PorPaginas
              className="divide-y divide-borde"
              renglones={f.cambios.map((c, i) => (
                <li key={i} className="py-2">
                  {c.detalle}
                  <span className="block text-xs text-suave">
                    {c.por}, {fechaHora(c.fecha)}
                  </span>
                </li>
              ))}
            />
          )}
        </Seccion>
      )}

      </div>
  );
}

function Renglon({ ruta, nombre, detalle, fecha }: { ruta: string; nombre: string; detalle: string; fecha: string }) {
  return (
    <li className="flex flex-wrap justify-between gap-x-4 py-2">
      <Link href={ruta} prefetch={false} className="font-medium text-marca-700 underline">
        {nombre}
      </Link>
      <span className="text-suave">
        {detalle}, {fechaHora(fecha)}
      </span>
    </li>
  );
}
