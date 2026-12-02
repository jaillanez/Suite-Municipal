import { Search } from 'lucide-react';
import type { Metadata } from 'next';

import { CLASE_CAMPO } from '@/components/Modal';
import { llamarApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import {
  type CatalogoApi,
  claseEstado,
  ESTADOS_NECESIDAD,
  ejercicioElegido,
  type NecesidadApi,
  type PartidaBreveApi,
  pesos,
} from '@/lib/presupuesto';

import { Accion } from '../Accion';
import { accionNecesidad } from '../acciones';
import { accesoPresupuesto, mensajeError, type Parametros, parametro } from '../datos';
import { SelectorEjercicio } from '../SelectorEjercicio';
import { FormularioNecesidad } from './FormularioNecesidad';

export const metadata: Metadata = { title: 'Necesidades' };

export default async function Necesidades({ searchParams }: { searchParams: Promise<Parametros> }) {
  const [resultado, p] = await Promise.all([accesoPresupuesto(), searchParams]);
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!acceso.hacienda && acceso.sectores.length === 0) return null;
  const ejercicio = ejercicioElegido(acceso.ejercicios, parametro(p, 'anio', 4));
  if (!ejercicio) {
    return <p className="rounded-md border border-borde bg-white p-4 text-suave">Todavía no hay un ejercicio abierto.</p>;
  }
  const anio = ejercicio.anio;
  const sector = parametro(p, 'sector');
  const estado = parametro(p, 'estado', 12);
  const abierto = ejercicio.estado === 'preparacion';

  let necesidades: NecesidadApi[] = [];
  let catalogo: CatalogoApi | null = null;
  let error: string | null = null;
  try {
    const qs = new URLSearchParams({ sector, estado });
    [necesidades, catalogo] = await Promise.all([
      llamarApi<NecesidadApi[]>(`/api/v1/presupuesto/ejercicios/${anio}/necesidades?${qs.toString()}`),
      llamarApi<CatalogoApi>('/api/v1/presupuesto/catalogos'),
    ]);
  } catch (e) {
    error = mensajeError(e, 'No pudimos cargar las necesidades.');
  }

  // Para aprobar, Hacienda elige una partida habilitada para el sector de la necesidad.
  const partidas = new Map<string, PartidaBreveApi[]>();
  if (acceso.hacienda && abierto) {
    const sectores = [...new Set(necesidades.filter((n) => n.estado === 'enviada').map((n) => n.sector_codigo))];
    try {
      const listas = await Promise.all(
        sectores.map((s) =>
          llamarApi<PartidaBreveApi[]>(`/api/v1/presupuesto/partidas-habilitadas?sector=${encodeURIComponent(s)}`),
        ),
      );
      sectores.forEach((s, i) => partidas.set(s, listas[i] ?? []));
    } catch (e) {
      error = mensajeError(e, 'No pudimos cargar las partidas.');
    }
  }
  const nombreSector = new Map(acceso.sectores.map((s) => [s.codigo, s.nombre]));
  const total = necesidades.filter((n) => n.estado !== 'anulada').reduce((t, n) => t + Number(n.costo_total), 0);

  return (
    <section aria-labelledby="t-necesidades" className="space-y-4">
      <SelectorEjercicio ejercicios={acceso.ejercicios} elegido={ejercicio} />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-necesidades" className="text-lg font-semibold">
            Necesidades
          </h2>
          <p className="text-sm text-suave">
            Un registro por cada requerimiento. Se guarda como borrador y, cuando está completo, se envía a Hacienda.
          </p>
        </div>
        {abierto && catalogo && !error && (
          <FormularioNecesidad anio={anio} sectores={acceso.sectores} catalogo={catalogo.items} />
        )}
      </div>
      {!abierto && (
        <p className="rounded-md border border-borde bg-white p-3 text-sm text-suave">
          El anteproyecto {anio} está cerrado: las necesidades se pueden consultar pero no modificar.
        </p>
      )}

      <form role="search" className="grid gap-3 rounded-lg border border-borde bg-white p-4 sm:grid-cols-3">
        <input type="hidden" name="anio" value={anio} />
        {acceso.hacienda && (
          <div>
            <label htmlFor="f-sector" className="block text-sm font-medium">
              Sector
            </label>
            <select id="f-sector" name="sector" defaultValue={sector} className={CLASE_CAMPO}>
              <option value="">Todos</option>
              {acceso.sectores.map((s) => (
                <option key={s.codigo} value={s.codigo}>
                  {s.nombre}
                </option>
              ))}
            </select>
          </div>
        )}
        <div>
          <label htmlFor="f-estado" className="block text-sm font-medium">
            Estado
          </label>
          <select id="f-estado" name="estado" defaultValue={estado} className={CLASE_CAMPO}>
            <option value="">Todas menos anuladas</option>
            {ESTADOS_NECESIDAD.map((e) => (
              <option key={e.valor} value={e.valor}>
                {e.etiqueta}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-end">
          <button
            type="submit"
            className="inline-flex items-center gap-1 rounded-md border border-borde bg-white px-3 py-2 text-sm hover:bg-fondo"
          >
            <Search aria-hidden className="size-4" />
            Filtrar
          </button>
        </div>
      </form>

      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : necesidades.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-suave">
          {sector || estado ? 'No hay necesidades con este filtro.' : 'Todavía no hay necesidades cargadas.'}
        </p>
      ) : (
        <>
          <p className="text-sm text-suave" aria-live="polite">
            {necesidades.length} {necesidades.length === 1 ? 'necesidad' : 'necesidades'} · Costo anual:{' '}
            {pesos(total.toFixed(2))}
          </p>
          <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
            {necesidades.map((n) => (
              <li key={n.id} className="flex flex-col gap-3 p-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2">
                    <span className={claseEstado(n.estado)}>{n.estado_etiqueta}</span>
                    <span className="rounded bg-fondo px-2 py-0.5 text-xs">Prioridad {n.prioridad_etiqueta.toLowerCase()}</span>
                    <span className="text-xs text-suave">{nombreSector.get(n.sector_codigo) ?? n.sector_codigo}</span>
                  </p>
                  <p className="mt-1 font-medium">{n.descripcion}</p>
                  <p className="text-sm text-suave">
                    {n.tipo} · {n.rubro}
                    {n.dependencia && ` · ${n.dependencia}`}
                  </p>
                  <p className="mt-1 text-sm">
                    {Number(n.cantidad).toLocaleString('es-AR')} {n.unidad.toLowerCase()} · {n.frecuencia.toLowerCase()} ·{' '}
                    {pesos(n.costo_unitario)} c/u → <strong>{pesos(n.costo_total)}</strong> por año
                    {n.costo_total_manual && ' (total excepcional)'}
                  </p>
                  {n.fundamentacion && <p className="mt-1 text-sm text-suave">Fundamentación: {n.fundamentacion}</p>}
                  {n.partida_formateada && (
                    <p className="mt-1 text-sm">
                      Partida: <span className="font-mono">{n.partida_formateada}</span>
                    </p>
                  )}
                  {n.observacion_hacienda && (
                    <p className={`mt-1 text-sm ${n.estado === 'devuelta' ? 'text-error' : 'text-suave'}`}>
                      Hacienda: {n.observacion_hacienda}
                    </p>
                  )}
                  <p className="mt-1 text-xs text-suave">
                    Cargada por {n.creado_por} · Última modificación {fechaHora(n.actualizado_en)} por {n.actualizado_por}
                  </p>
                </div>
                {abierto && (
                  <div className="flex shrink-0 flex-wrap gap-2">
                    {n.editable && catalogo && (
                      <FormularioNecesidad anio={anio} sectores={acceso.sectores} catalogo={catalogo.items} necesidad={n} />
                    )}
                    {n.editable && (
                      <Accion
                        accion={accionNecesidad}
                        ocultos={{ id: n.id, accion: 'enviar' }}
                        texto="Enviar a Hacienda"
                        variante="principal"
                        titulo="Enviar la necesidad a Hacienda"
                        descripcion="Después de enviarla no se puede modificar, salvo que Hacienda la devuelva."
                        accesible={n.descripcion}
                      />
                    )}
                    {n.editable && (
                      <Accion
                        accion={accionNecesidad}
                        ocultos={{ id: n.id, accion: 'anular' }}
                        texto="Anular"
                        variante="peligro"
                        titulo="Anular la necesidad"
                        descripcion="La necesidad no se borra: queda anulada y registrada. No se suma al presupuesto."
                        accesible={n.descripcion}
                      />
                    )}
                    {acceso.hacienda && n.estado === 'enviada' && (
                      <Accion
                        accion={accionNecesidad}
                        ocultos={{ id: n.id, accion: 'aprobar' }}
                        texto="Aprobar"
                        variante="exito"
                        titulo="Aprobar la necesidad"
                        descripcion={`Su costo (${pesos(n.costo_total)}) se suma a la proyección del sector en la partida que elijas.`}
                        observacion="opcional"
                        accesible={n.descripcion}
                      >
                        <label htmlFor={`partida-${n.id}`} className="mt-4 block text-sm font-medium">
                          Partida
                        </label>
                        <select id={`partida-${n.id}`} name="partida_codigo" required className={CLASE_CAMPO}>
                          <option value="">Elegí la partida</option>
                          {(partidas.get(n.sector_codigo) ?? []).map((pa) => (
                            <option key={pa.codigo} value={pa.codigo}>
                              {pa.codigo_formateado} {pa.descripcion}
                              {pa.asignacion === 'compartida' ? ' (compartida)' : ''}
                            </option>
                          ))}
                        </select>
                      </Accion>
                    )}
                    {acceso.hacienda && (n.estado === 'enviada' || n.estado === 'aprobada') && (
                      <Accion
                        accion={accionNecesidad}
                        ocultos={{ id: n.id, accion: 'devolver' }}
                        texto="Devolver"
                        titulo="Devolver la necesidad al sector"
                        descripcion="El sector la va a ver con tu explicación, la corrige y la vuelve a enviar."
                        observacion="obligatoria"
                        etiquetaObservacion="Qué tiene que corregir el sector"
                        accesible={n.descripcion}
                      />
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
