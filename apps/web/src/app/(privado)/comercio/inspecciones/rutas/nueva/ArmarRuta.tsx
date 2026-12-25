'use client';

import { useRouter } from 'next/navigation';
import { useId, useState, useTransition } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/lib/clases';
import type { CandidataApi, CandidatasApi, ComercioFilaApi, InspectorApi, OpcionesPadronApi } from '@/lib/comercio';

import { useAviso } from '../../../../presupuesto/Avisos';
import { CAJA, Vacio } from '../../../../rentas/contribuyentes/Listas';
import { type Lectura, buscarPadron, comerciosDeTramo, comerciosPorFiltro, crearRuta } from '../../../acciones';

type Tipo = 'habilitaciones' | 'reclamos' | 'comercios';

/** Algo para visitar, venga de donde venga. */
interface Lugar {
  tipo: Tipo;
  id: string;
  nombre: string;
  domicilio: string;
  detalle: string;
}

const clave = (l: Lugar) => `${l.tipo}:${l.id}`;

const deCandidata = (tipo: Tipo) => (c: CandidataApi): Lugar => ({
  tipo,
  id: c.id,
  nombre: c.nombre || c.codigo,
  domicilio: c.domicilio,
  detalle: [c.nombre && c.codigo, c.detalle].filter(Boolean).join(' · '),
});

const deComercio = (c: ComercioFilaApi, extra = ''): Lugar => ({
  tipo: 'comercios',
  id: c.id,
  nombre: c.nombre,
  domicilio: c.domicilio || 'Sin domicilio',
  detalle: [c.rubro, extra].filter(Boolean).join(' · '),
});

const MODOS = [
  { valor: 'pedidas', etiqueta: 'Inspecciones pedidas' },
  { valor: 'buscar', etiqueta: 'Buscar un comercio' },
  { valor: 'filtro', etiqueta: 'Por rubro o zona' },
  { valor: 'tramo', etiqueta: 'Por tramo de calle' },
] as const;
type Modo = (typeof MODOS)[number]['valor'];

function Elegir({
  lugares,
  elegidos,
  alCambiar,
  vacia,
}: {
  lugares: Lugar[];
  elegidos: Map<string, Lugar>;
  alCambiar: (lugares: Lugar[], agregar: boolean) => void;
  vacia: string;
}) {
  if (lugares.length === 0) return <Vacio>{vacia}</Vacio>;
  const todos = lugares.every((l) => elegidos.has(clave(l)));
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="text-suave">{lugares.length === 1 ? '1 lugar' : `${lugares.length} lugares`}</p>
        <button type="button" onClick={() => alCambiar(lugares, !todos)} className="text-marca-700 underline">
          {todos ? 'Quitar todos' : 'Elegir todos'}
        </button>
      </div>
      <ul className="max-h-96 divide-y divide-borde overflow-y-auto">
        {lugares.map((l) => (
          <li key={clave(l)}>
            <label className="flex cursor-pointer items-start gap-3 py-2">
              <input
                type="checkbox"
                className="mt-1 size-4"
                checked={elegidos.has(clave(l))}
                onChange={(e) => alCambiar([l], e.target.checked)}
              />
              <span className="min-w-0">
                <span className="block font-medium">{l.nombre}</span>
                <span className="block text-suave">{l.domicilio}</span>
                {l.detalle && <span className="block text-xs break-words text-suave">{l.detalle}</span>}
              </span>
            </label>
          </li>
        ))}
      </ul>
    </>
  );
}

export function ArmarRuta({
  hoy,
  candidatas,
  inspectores,
  opciones,
}: {
  hoy: string;
  candidatas: CandidatasApi;
  inspectores: InspectorApi[];
  opciones: OpcionesPadronApi;
}) {
  const [modo, setModo] = useState<Modo>('pedidas');
  const [elegidos, setElegidos] = useState<Map<string, Lugar>>(new Map());
  const [encontrados, setEncontrados] = useState<{ modo: Modo; lugares: Lugar[]; aviso: string } | null>(null);
  const [error, setError] = useState('');
  const [buscando, buscar] = useTransition();
  const [fecha, setFecha] = useState(hoy);
  const [nombre, setNombre] = useState('');
  const [inspector, setInspector] = useState('');
  const [errorRuta, setErrorRuta] = useState('');
  const [creando, crear] = useTransition();
  const avisar = useAviso();
  const router = useRouter();
  const id = useId();

  function cambiar(lugares: Lugar[], agregar: boolean) {
    setElegidos((antes) => {
      const m = new Map(antes);
      for (const l of lugares) {
        if (agregar) m.set(clave(l), l);
        else m.delete(clave(l));
      }
      return m;
    });
  }

  function consultar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const t = (campo: string) => String(f.get(campo) ?? '').trim();
    const de = modo;
    buscar(async () => {
      let r: Lectura<{ lugares: Lugar[]; aviso: string }>;
      if (de === 'tramo') {
        const x = await comerciosDeTramo({ calle: t('calle'), desde: t('desde'), hasta: t('hasta'), radio: t('radio') });
        r = x.ok
          ? {
              ok: true,
              datos: {
                aviso: x.datos.aviso,
                lugares: x.datos.comercios.map((c) =>
                  deComercio(c.comercio, c.sobre_la_calle ? '' : `a ${c.distancia_m} m del tramo`),
                ),
              },
            }
          : x;
      } else if (de === 'filtro') {
        const x = await comerciosPorFiltro({
          rubro: t('rubro'),
          localidad: t('localidad'),
          investigado: t('investigado'),
          meses: t('meses'),
        });
        r = x.ok ? { ok: true, datos: { aviso: '', lugares: x.datos.map((c) => deComercio(c)) } } : x;
      } else {
        const x = await buscarPadron({ q: t('q') });
        r = x.ok ? { ok: true, datos: { aviso: '', lugares: x.datos.comercios.map((c) => deComercio(c)) } } : x;
      }
      setError(r.ok ? '' : r.mensaje);
      setEncontrados(r.ok ? { modo: de, ...r.datos } : null);
    });
  }

  function guardar() {
    const de = (tipo: Tipo) => [...elegidos.values()].filter((l) => l.tipo === tipo).map((l) => l.id);
    setErrorRuta('');
    crear(async () => {
      const r = await crearRuta({
        fecha,
        nombre,
        inspector_id: inspector || null,
        comercios: de('comercios'),
        habilitaciones: de('habilitaciones'),
        reclamos: de('reclamos'),
      });
      if (!r.ok) {
        setErrorRuta(r.mensaje);
        return;
      }
      avisar('Ruta creada.');
      router.push(`/comercio/inspecciones/rutas/${r.datos.fila.id}`);
    });
  }

  const pedidas = [
    ...candidatas.habilitaciones.map(deCandidata('habilitaciones')),
    ...candidatas.reclamos.map(deCandidata('reclamos')),
  ];
  const campo = (nombreCampo: string) => `${id}-${nombreCampo}`;

  return (
    <div className="grid items-start gap-5 text-sm lg:grid-cols-[1fr_22rem]">
      <section aria-labelledby="t-lugares" className={CAJA}>
        <h2 id="t-lugares" className="text-base font-semibold">
          Qué visitar
        </h2>
        <div role="group" aria-label="Cómo elegir los lugares" className="mt-3 flex flex-wrap gap-2">
          {MODOS.map((m) => (
            <button
              key={m.valor}
              type="button"
              aria-pressed={modo === m.valor}
              onClick={() => {
                setModo(m.valor);
                setError('');
              }}
              className={`rounded-full border px-3 py-1 ${
                modo === m.valor ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
              }`}
            >
              {m.etiqueta}
              {m.valor === 'pedidas' && ` (${pedidas.length})`}
            </button>
          ))}
        </div>

        {modo !== 'pedidas' && (
          <form key={modo} onSubmit={consultar} className="mt-4 grid items-end gap-3 sm:grid-cols-4">
            {modo === 'buscar' && (
              <div className="sm:col-span-3">
                <label htmlFor={campo('q')} className="font-medium">
                  Nombre, inscripción, CUIT o domicilio
                </label>
                <input id={campo('q')} name="q" required maxLength={120} autoComplete="off" className={CLASE_CAMPO} />
              </div>
            )}
            {modo === 'filtro' && (
              <>
                <div className="sm:col-span-2">
                  <label htmlFor={campo('rubro')} className="font-medium">
                    Rubro
                  </label>
                  <select id={campo('rubro')} name="rubro" className={CLASE_CAMPO}>
                    <option value="">Cualquiera</option>
                    {opciones.rubros.map((r) => (
                      <option key={r}>{r}</option>
                    ))}
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <label htmlFor={campo('localidad')} className="font-medium">
                    Localidad
                  </label>
                  <select id={campo('localidad')} name="localidad" className={CLASE_CAMPO}>
                    <option value="">Cualquiera</option>
                    {opciones.localidades.map((l) => (
                      <option key={l}>{l}</option>
                    ))}
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <label htmlFor={campo('investigado')} className="font-medium">
                    Relevados
                  </label>
                  <select id={campo('investigado')} name="investigado" className={CLASE_CAMPO}>
                    <option value="">Todos</option>
                    <option value="true">Solo los relevados</option>
                    <option value="false">Solo los que faltan</option>
                  </select>
                </div>
                <div>
                  <label htmlFor={campo('meses')} className="font-medium">
                    Meses sin visita
                  </label>
                  <input id={campo('meses')} name="meses" type="number" min={1} max={120} className={CLASE_CAMPO} />
                </div>
              </>
            )}
            {modo === 'tramo' && (
              <>
                <div className="sm:col-span-4">
                  <label htmlFor={campo('calle')} className="font-medium">
                    Calle
                  </label>
                  <input
                    id={campo('calle')}
                    name="calle"
                    required
                    maxLength={200}
                    autoComplete="off"
                    placeholder="Av. Libertador Oeste"
                    className={CLASE_CAMPO}
                  />
                </div>
                <div>
                  <label htmlFor={campo('desde')} className="font-medium">
                    Del número
                  </label>
                  <input id={campo('desde')} name="desde" type="number" min={0} max={99999} required className={CLASE_CAMPO} />
                </div>
                <div>
                  <label htmlFor={campo('hasta')} className="font-medium">
                    Al número
                  </label>
                  <input id={campo('hasta')} name="hasta" type="number" min={0} max={99999} required className={CLASE_CAMPO} />
                </div>
                <div>
                  <label htmlFor={campo('radio')} className="font-medium">
                    Y alrededor (metros)
                  </label>
                  <input id={campo('radio')} name="radio" type="number" min={0} max={2000} defaultValue={0} className={CLASE_CAMPO} />
                </div>
              </>
            )}
            <button type="submit" disabled={buscando} className={CLASE_BOTON_SECUNDARIO}>
              {buscando ? 'Buscando…' : 'Buscar'}
            </button>
          </form>
        )}

        <div aria-live="polite" className="mt-4">
          {error && (
            <p role="alert" className="text-error">
              {error}
            </p>
          )}
          {modo === 'pedidas' ? (
            <Elegir lugares={pedidas} elegidos={elegidos} alCambiar={cambiar} vacia="No hay inspecciones pedidas." />
          ) : (
            encontrados?.modo === modo && (
              <>
                {encontrados.aviso && encontrados.lugares.length > 0 && (
                  <p className="mb-2 text-amber-900">{encontrados.aviso}</p>
                )}
                <Elegir
                  lugares={encontrados.lugares}
                  elegidos={elegidos}
                  alCambiar={cambiar}
                  vacia={encontrados.aviso || 'No hay ninguno que coincida.'}
                />
              </>
            )
          )}
        </div>
      </section>

      <section aria-labelledby="t-ruta" className={`${CAJA} lg:sticky lg:top-4`}>
        <h2 id="t-ruta" className="text-base font-semibold">
          La ruta ({elegidos.size === 1 ? '1 parada' : `${elegidos.size} paradas`})
        </h2>
        {elegidos.size > 0 && (
          <ul className="mt-2 max-h-60 divide-y divide-borde overflow-y-auto">
            {[...elegidos.values()].map((l) => (
              <li key={clave(l)} className="flex items-start justify-between gap-2 py-1.5">
                <span className="min-w-0">
                  {l.nombre}
                  <span className="block text-xs text-suave">{l.domicilio}</span>
                </span>
                <button type="button" onClick={() => cambiar([l], false)} className="shrink-0 text-marca-700 underline">
                  Quitar<span className="sr-only"> {l.nombre}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-3 space-y-3">
          <div>
            <label htmlFor={campo('fecha')} className="font-medium">
              Día
            </label>
            <CampoFecha id={campo('fecha')} name="fecha" value={fecha} alCambiar={setFecha} required min={hoy} className={CLASE_CAMPO} />
          </div>
          <div>
            <label htmlFor={campo('inspector')} className="font-medium">
              Inspector
            </label>
            <select id={campo('inspector')} value={inspector} onChange={(e) => setInspector(e.target.value)} className={CLASE_CAMPO}>
              <option value="">Lo asigno después</option>
              {inspectores.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.nombre}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor={campo('nombre')} className="font-medium">
              Nombre <span className="font-normal text-suave">(opcional)</span>
            </label>
            <input
              id={campo('nombre')}
              value={nombre}
              onChange={(e) => setNombre(e.target.value)}
              maxLength={160}
              autoComplete="off"
              placeholder="Centro, a la mañana"
              className={CLASE_CAMPO}
            />
          </div>
          {errorRuta && (
            <p role="alert" className="text-error">
              {errorRuta}
            </p>
          )}
          <button
            type="button"
            disabled={creando || elegidos.size === 0 || !fecha}
            onClick={guardar}
            className={`${CLASE_BOTON_PRINCIPAL} w-full`}
          >
            {creando ? 'Creando…' : 'Crear la ruta'}
          </button>
        </div>
      </section>
    </div>
  );
}
