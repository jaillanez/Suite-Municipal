import { Search } from 'lucide-react';
import type { Metadata } from 'next';

import { CLASE_CAMPO } from '@/components/Modal';
import { llamarApi } from '@/lib/api';
import { claseEstado, ejercicioElegido, pesos, porcentaje, type ProyeccionApi } from '@/lib/presupuesto';

import { Accion } from '../Accion';
import { accionProyeccion } from '../acciones';
import { accesoPresupuesto, mensajeError, type Parametros, parametro } from '../datos';
import { SelectorEjercicio } from '../SelectorEjercicio';
import { FormularioLinea } from './FormularioLinea';

export const metadata: Metadata = { title: 'Proyección por sector' };

function normalizar(t: string): string {
  return t
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase();
}

export default async function Proyeccion({ searchParams }: { searchParams: Promise<Parametros> }) {
  const [resultado, p] = await Promise.all([accesoPresupuesto(), searchParams]);
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!acceso.hacienda && acceso.sectores.length === 0) return null;
  const ejercicio = ejercicioElegido(acceso.ejercicios, parametro(p, 'anio', 4));
  if (!ejercicio) {
    return <p className="rounded-md border border-borde bg-white p-4 text-suave">Todavía no hay un ejercicio abierto.</p>;
  }
  const anio = ejercicio.anio;
  const pedido = parametro(p, 'sector');
  const sector = acceso.sectores.find((s) => s.codigo === pedido)?.codigo ?? (acceso.hacienda ? '' : acceso.sectores[0]?.codigo ?? '');
  const q = parametro(p, 'q', 100);

  let vista: ProyeccionApi | null = null;
  let error: string | null = null;
  if (sector) {
    try {
      vista = await llamarApi<ProyeccionApi>(
        `/api/v1/presupuesto/ejercicios/${anio}/proyeccion/${encodeURIComponent(sector)}`,
      );
    } catch (e) {
      error = mensajeError(e, 'No pudimos cargar la proyección.');
    }
  }
  const buscado = normalizar(q);
  const lineas = (vista?.lineas ?? []).filter(
    (l) => !buscado || normalizar(`${l.codigo_formateado} ${l.partida_codigo} ${l.descripcion}`).includes(buscado),
  );
  const ocultosSector = { anio: String(anio), sector };

  return (
    <section aria-labelledby="t-proyeccion" className="space-y-4">
      <SelectorEjercicio ejercicios={acceso.ejercicios} elegido={ejercicio} extra={sector ? { sector } : {}} />
      <div>
        <h2 id="t-proyeccion" className="text-lg font-semibold">
          Proyección por sector
        </h2>
        <p className="text-sm text-suave">
          Una línea por cada partida que usa el sector. La base es el crédito vigente {anio - 1} con la pauta (solo
          partidas directas) o un monto propio justificado; a eso se suman las necesidades aprobadas.
        </p>
      </div>

      <form role="search" className="grid gap-3 rounded-lg border border-borde bg-white p-4 sm:grid-cols-3">
        <input type="hidden" name="anio" value={anio} />
        {acceso.sectores.length > 1 ? (
          <div>
            <label htmlFor="f-sector" className="block text-sm font-medium">
              Sector
            </label>
            <select id="f-sector" name="sector" defaultValue={sector} className={CLASE_CAMPO}>
              <option value="">Elegí un sector</option>
              {acceso.sectores.map((s) => (
                <option key={s.codigo} value={s.codigo}>
                  {s.nombre}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <input type="hidden" name="sector" value={sector} />
        )}
        <div>
          <label htmlFor="f-q" className="block text-sm font-medium">
            Buscar partida
          </label>
          <input id="f-q" name="q" defaultValue={q} maxLength={100} placeholder="Código o descripción" className={CLASE_CAMPO} />
        </div>
        <div className="flex items-end">
          <button
            type="submit"
            className="inline-flex items-center gap-1 rounded-md border border-borde bg-white px-3 py-2 text-sm hover:bg-fondo"
          >
            <Search aria-hidden className="size-4" />
            Ver
          </button>
        </div>
      </form>

      {!sector ? (
        <p className="rounded-md border border-borde bg-white p-4 text-suave">Elegí un sector para ver su proyección.</p>
      ) : error || !vista ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : (
        <>
          <div className="flex flex-col gap-3 rounded-lg border border-borde bg-white p-4 md:flex-row md:items-start md:justify-between">
            <div>
              <p className="flex flex-wrap items-center gap-2 font-semibold">
                {vista.sector_nombre}
                <span className={claseEstado(vista.estado)}>{vista.estado_etiqueta}</span>
              </p>
              {vista.observacion_hacienda && (
                <p className={`mt-1 text-sm ${vista.estado === 'devuelta' ? 'text-error' : 'text-suave'}`}>
                  Hacienda: {vista.observacion_hacienda}
                </p>
              )}
              <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
                <div>
                  <dt className="text-xs text-suave">Total del sector</dt>
                  <dd className="font-semibold">{pesos(vista.total)}</dd>
                </div>
                <div>
                  <dt className="text-xs text-suave">Necesidades aprobadas</dt>
                  <dd>{pesos(vista.total_necesidades)}</dd>
                </div>
                <div>
                  <dt className="text-xs text-suave">Directas contra {anio - 1}</dt>
                  <dd>{porcentaje(vista.variacion_directas)}</dd>
                </div>
                <div>
                  <dt className="text-xs text-suave">Con monto propio</dt>
                  <dd>
                    {vista.lineas_propias} de {vista.lineas.length}
                  </dd>
                </div>
              </dl>
            </div>
            <div className="flex shrink-0 flex-wrap gap-2">
              {vista.puede_enviar && (
                <Accion
                  accion={accionProyeccion}
                  ocultos={{ ...ocultosSector, accion: 'enviar' }}
                  texto="Enviar a Hacienda"
                  variante="principal"
                  titulo="Enviar la proyección a Hacienda"
                  descripcion={`Se envían las ${vista.lineas.length} partidas del sector por ${pesos(vista.total)}. Las bases quedan fijas y no se pueden cambiar, salvo que Hacienda la devuelva.`}
                />
              )}
              {vista.puede_revisar && (
                <>
                  <Accion
                    accion={accionProyeccion}
                    ocultos={{ ...ocultosSector, accion: 'aprobar' }}
                    texto="Aprobar"
                    variante="exito"
                    titulo={`Aprobar la proyección de ${vista.sector_nombre}`}
                    descripcion={`Total: ${pesos(vista.total)}. Pasa al consolidado como aprobada.`}
                    observacion="opcional"
                  />
                  <Accion
                    accion={accionProyeccion}
                    ocultos={{ ...ocultosSector, accion: 'devolver' }}
                    texto="Devolver"
                    titulo={`Devolver la proyección de ${vista.sector_nombre}`}
                    descripcion="El sector la va a ver con tu explicación, la corrige y la vuelve a enviar."
                    observacion="obligatoria"
                    etiquetaObservacion="Qué tiene que corregir el sector"
                  />
                </>
              )}
              {acceso.hacienda && vista.estado === 'aprobada' && ejercicio.estado === 'preparacion' && (
                <Accion
                  accion={accionProyeccion}
                  ocultos={{ ...ocultosSector, accion: 'devolver' }}
                  texto="Devolver al sector"
                  titulo={`Devolver la proyección de ${vista.sector_nombre}`}
                  descripcion="Ya estaba aprobada. El sector la va a poder corregir y reenviar."
                  observacion="obligatoria"
                  etiquetaObservacion="Qué tiene que corregir el sector"
                />
              )}
            </div>
          </div>

          {!vista.editable && ejercicio.estado === 'preparacion' && !acceso.hacienda && (
            <p className="rounded-md border border-borde bg-white p-3 text-sm text-suave">
              La proyección ya está en manos de Hacienda. Si hay que cambiarla, Hacienda la tiene que devolver.
            </p>
          )}

          <p className="text-sm text-suave" aria-live="polite">
            {lineas.length} {lineas.length === 1 ? 'partida' : 'partidas'}
            {q && ` con «${q}»`}
          </p>
          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            <table className="w-full min-w-[56rem] text-sm">
              <caption className="sr-only">Partidas del sector {vista.sector_nombre}</caption>
              <thead className="bg-fondo text-left text-xs text-suave">
                <tr>
                  <th scope="col" className="p-2">Partida</th>
                  <th scope="col" className="p-2 text-right">Vigente {anio - 2}</th>
                  <th scope="col" className="p-2 text-right">Vigente {anio - 1}</th>
                  <th scope="col" className="p-2">Base {anio}</th>
                  <th scope="col" className="p-2 text-right">Necesidades</th>
                  <th scope="col" className="p-2 text-right">Total {anio}</th>
                  <th scope="col" className="p-2 text-right">Variación</th>
                  {vista.editable && (
                    <th scope="col" className="p-2">
                      <span className="sr-only">Acciones</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {lineas.map((l) => (
                  <tr key={l.partida_codigo} className="align-top">
                    <td className="p-2">
                      <span className="block font-mono text-xs">{l.codigo_formateado}</span>
                      {l.descripcion}
                      {l.asignacion === 'compartida' && (
                        <span className="ml-1 rounded bg-fondo px-1.5 py-0.5 text-xs">Compartida</span>
                      )}
                    </td>
                    <td className="p-2 text-right whitespace-nowrap text-suave">{pesos(l.base_previa)}</td>
                    <td className="p-2 text-right whitespace-nowrap text-suave">{pesos(l.base_anterior)}</td>
                    <td className="p-2">
                      <span className="whitespace-nowrap">{pesos(l.monto_base)}</span>
                      <span className="block text-xs text-suave">{l.metodo_etiqueta}</span>
                      {l.metodo === 'propio' && l.justificacion && (
                        <span className="block text-xs text-suave">{l.justificacion}</span>
                      )}
                    </td>
                    <td className="p-2 text-right whitespace-nowrap">
                      {pesos(l.necesidades)}
                      {l.cantidad_necesidades > 0 && (
                        <span className="block text-xs text-suave">
                          {l.cantidad_necesidades} {l.cantidad_necesidades === 1 ? 'aprobada' : 'aprobadas'}
                        </span>
                      )}
                    </td>
                    <td className="p-2 text-right font-semibold whitespace-nowrap">{pesos(l.total)}</td>
                    <td className="p-2 text-right whitespace-nowrap">{porcentaje(l.variacion)}</td>
                    {vista.editable && (
                      <td className="p-2 text-right">
                        <FormularioLinea anio={anio} sector={vista.sector_codigo} linea={l} />
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
