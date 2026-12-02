import type { Metadata } from 'next';
import Link from 'next/link';

import { llamarApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import {
  claseEstado,
  type ConsolidadoApi,
  ejercicioElegido,
  type HistorialApi,
  pesos,
  porcentaje,
} from '@/lib/presupuesto';

import { Accion } from '../Accion';
import { cerrarEjercicio, reabrirEjercicio } from '../acciones';
import { accesoPresupuesto, mensajeError, type Parametros, parametro } from '../datos';
import { SelectorEjercicio } from '../SelectorEjercicio';

export const metadata: Metadata = { title: 'Consolidado del presupuesto' };

const VISTAS = [
  { valor: 'sector', etiqueta: 'Por sector' },
  { valor: 'objeto', etiqueta: 'Por objeto del gasto' },
  { valor: 'partida', etiqueta: 'Por partida' },
];

export default async function Consolidado({ searchParams }: { searchParams: Promise<Parametros> }) {
  const [resultado, p] = await Promise.all([accesoPresupuesto(), searchParams]);
  if (!resultado.ok || !resultado.acceso.hacienda) {
    return resultado.ok ? (
      <p className="rounded-md border border-borde bg-white p-4 text-suave">El consolidado lo ve solo Hacienda.</p>
    ) : null;
  }
  const { acceso } = resultado;
  const ejercicio = ejercicioElegido(acceso.ejercicios, parametro(p, 'anio', 4));
  if (!ejercicio) {
    return <p className="rounded-md border border-borde bg-white p-4 text-suave">Todavía no hay un ejercicio abierto.</p>;
  }
  const anio = ejercicio.anio;
  const vistaPedida = parametro(p, 'vista', 10);
  const vista = VISTAS.some((v) => v.valor === vistaPedida) ? vistaPedida : 'sector';
  const version = Number(parametro(p, 'version', 4)) || 0;

  let datos: ConsolidadoApi | null = null;
  let historial: HistorialApi[] = [];
  let error: string | null = null;
  try {
    [datos, historial] = await Promise.all([
      llamarApi<ConsolidadoApi>(
        version
          ? `/api/v1/presupuesto/ejercicios/${anio}/versiones/${version}`
          : `/api/v1/presupuesto/ejercicios/${anio}/consolidado`,
      ),
      llamarApi<HistorialApi[]>(`/api/v1/presupuesto/ejercicios/${anio}/historial`),
    ]);
  } catch (e) {
    error = mensajeError(e, 'No pudimos cargar el consolidado.');
  }
  const abierto = ejercicio.estado === 'preparacion';
  const base = `/presupuesto/consolidado?anio=${anio}${version ? `&version=${version}` : ''}`;

  return (
    <section aria-labelledby="t-consolidado" className="space-y-4">
      <SelectorEjercicio ejercicios={acceso.ejercicios} elegido={ejercicio} />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-consolidado" className="text-lg font-semibold">
            {version ? `Versión ${version} cerrada del anteproyecto ${anio}` : `Consolidado del anteproyecto ${anio}`}
          </h2>
          <p className="text-sm text-suave">
            {version
              ? 'Es la foto guardada al cerrar. No cambia aunque después se reabra el anteproyecto.'
              : 'Se calcula en el momento con lo que cargaron los sectores y las necesidades aprobadas.'}
          </p>
          {version > 0 && (
            <Link href={`/presupuesto/consolidado?anio=${anio}`} className="text-sm text-marca-700 underline">
              Volver al consolidado actual
            </Link>
          )}
        </div>
        {!version && datos && (
          <div className="flex shrink-0 flex-wrap gap-2">
            {abierto ? (
              <Accion
                accion={cerrarEjercicio}
                ocultos={{ anio: String(anio) }}
                texto="Cerrar anteproyecto"
                variante="principal"
                titulo={`Cerrar el anteproyecto ${anio}`}
                descripcion={`Se guarda la versión ${ejercicio.version + 1} por ${pesos(datos.total_proyectado)}. Mientras esté cerrado nadie puede modificar necesidades ni proyecciones.${
                  datos.sectores.some((s) => s.estado !== 'aprobada')
                    ? ` Atención: ${datos.sectores.filter((s) => s.estado !== 'aprobada').length} sectores no tienen su proyección aprobada; se toma lo que hay cargado.`
                    : ''
                }`}
              />
            ) : (
              <Accion
                accion={reabrirEjercicio}
                ocultos={{ anio: String(anio) }}
                texto="Reabrir"
                titulo={`Reabrir el anteproyecto ${anio}`}
                descripcion="La versión cerrada queda guardada. Al volver a cerrar se genera una versión nueva."
                observacion="obligatoria"
                etiquetaObservacion="Motivo de la reapertura"
              />
            )}
          </div>
        )}
      </div>

      {error || !datos ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : (
        <>
          <dl className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-borde bg-white p-3">
              <dt className="text-xs text-suave">Crédito vigente {anio - 2}</dt>
              <dd className="text-lg font-semibold">{pesos(datos.total_previa)}</dd>
            </div>
            <div className="rounded-lg border border-borde bg-white p-3">
              <dt className="text-xs text-suave">Crédito vigente {anio - 1}</dt>
              <dd className="text-lg font-semibold">{pesos(datos.total_anterior)}</dd>
            </div>
            <div className="rounded-lg border border-marca-600 bg-white p-3">
              <dt className="text-xs text-suave">Proyectado {anio}</dt>
              <dd className="text-lg font-semibold">{pesos(datos.total_proyectado)}</dd>
              <dd className="text-xs text-suave">{porcentaje(datos.variacion)} contra {anio - 1}</dd>
            </div>
          </dl>

          {(datos.pendientes_revision.length > 0 || datos.sin_sector.length > 0) && (
            <div className="space-y-2 rounded-lg border border-borde bg-white p-4 text-sm">
              {datos.pendientes_revision.length > 0 && (
                <p>
                  <strong>Esperan tu revisión:</strong> {datos.pendientes_revision.join(', ')}.
                </p>
              )}
              {datos.sin_sector.length > 0 && (
                <details>
                  <summary className="cursor-pointer">
                    <strong>{datos.sin_sector.length} partidas no las usa ningún sector</strong> (directas sin sector o
                    compartidas sin sectores habilitados). Quedan en cero.
                  </summary>
                  <ul className="mt-2 list-disc pl-5 text-suave">
                    {datos.sin_sector.map((x) => (
                      <li key={x}>{x}</li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          )}

          <nav aria-label="Vista del consolidado" className="flex flex-wrap gap-2">
            {VISTAS.map((v) => (
              <Link
                key={v.valor}
                href={`${base}&vista=${v.valor}`}
                aria-current={vista === v.valor ? 'page' : undefined}
                className={`rounded-full border px-3 py-1 text-sm ${
                  vista === v.valor ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
                }`}
              >
                {v.etiqueta}
              </Link>
            ))}
          </nav>

          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            {vista === 'sector' && (
              <table className="w-full min-w-[48rem] text-sm">
                <caption className="sr-only">Consolidado por sector</caption>
                <thead className="bg-fondo text-left text-xs text-suave">
                  <tr>
                    <th scope="col" className="p-2">Sector</th>
                    <th scope="col" className="p-2">Estado</th>
                    <th scope="col" className="p-2 text-right">Directas {anio - 1}</th>
                    <th scope="col" className="p-2 text-right">Necesidades aprobadas</th>
                    <th scope="col" className="p-2 text-right">Proyectado {anio}</th>
                    <th scope="col" className="p-2 text-right">Variación directas</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {datos.sectores.map((s) => (
                    <tr key={s.codigo}>
                      <td className="p-2">
                        {version ? (
                          s.nombre
                        ) : (
                          <Link href={`/presupuesto/proyeccion?anio=${anio}&sector=${s.codigo}`} className="text-marca-700 underline">
                            {s.nombre}
                          </Link>
                        )}
                      </td>
                      <td className="p-2">
                        <span className={claseEstado(s.estado)}>{s.estado_etiqueta}</span>
                      </td>
                      <td className="p-2 text-right whitespace-nowrap">{pesos(s.base_directas)}</td>
                      <td className="p-2 text-right whitespace-nowrap">{pesos(s.necesidades_aprobadas)}</td>
                      <td className="p-2 text-right font-semibold whitespace-nowrap">{pesos(s.proyectado)}</td>
                      <td className="p-2 text-right whitespace-nowrap">{porcentaje(s.variacion_directas)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {vista === 'objeto' && (
              <table className="w-full min-w-[40rem] text-sm">
                <caption className="sr-only">Consolidado por objeto del gasto</caption>
                <thead className="bg-fondo text-left text-xs text-suave">
                  <tr>
                    <th scope="col" className="p-2">Objeto del gasto</th>
                    <th scope="col" className="p-2 text-right">Vigente {anio - 1}</th>
                    <th scope="col" className="p-2 text-right">Proyectado {anio}</th>
                    <th scope="col" className="p-2 text-right">Variación</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {datos.objetos.map((o) => (
                    <tr key={o.prefijo}>
                      <td className="p-2">
                        <span className="mr-2 font-mono text-xs">{o.prefijo}</span>
                        {o.nombre}
                      </td>
                      <td className="p-2 text-right whitespace-nowrap">{pesos(o.base_anterior)}</td>
                      <td className="p-2 text-right font-semibold whitespace-nowrap">{pesos(o.proyectado)}</td>
                      <td className="p-2 text-right whitespace-nowrap">{porcentaje(o.variacion)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {vista === 'partida' && (
              <table className="w-full min-w-[56rem] text-sm">
                <caption className="sr-only">Consolidado por partida</caption>
                <thead className="bg-fondo text-left text-xs text-suave">
                  <tr>
                    <th scope="col" className="p-2">Partida</th>
                    <th scope="col" className="p-2 text-right">Vigente {anio - 2}</th>
                    <th scope="col" className="p-2 text-right">Vigente {anio - 1}</th>
                    <th scope="col" className="p-2 text-right">Proyectado {anio}</th>
                    <th scope="col" className="p-2 text-right">Variación</th>
                    <th scope="col" className="p-2">Apertura por sector</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {datos.partidas.map((x) => (
                    <tr key={x.codigo} className="align-top">
                      <td className="p-2">
                        <span className="block font-mono text-xs">{x.codigo_formateado}</span>
                        {x.descripcion}
                      </td>
                      <td className="p-2 text-right whitespace-nowrap text-suave">{pesos(x.base_previa)}</td>
                      <td className="p-2 text-right whitespace-nowrap text-suave">{pesos(x.base_anterior)}</td>
                      <td className="p-2 text-right font-semibold whitespace-nowrap">{pesos(x.proyectado)}</td>
                      <td className="p-2 text-right whitespace-nowrap">{porcentaje(x.variacion)}</td>
                      <td className="p-2 text-xs text-suave">
                        {x.sectores.map((s) => `${s.nombre}: ${pesos(s.total)}`).join(' · ') || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-historial">
            <h3 id="t-historial" className="font-semibold">
              Cierres y reaperturas
            </h3>
            {historial.length === 0 ? (
              <p className="mt-2 text-sm text-suave">Todavía no se cerró ninguna versión.</p>
            ) : (
              <ul className="mt-2 divide-y divide-borde text-sm">
                {historial.map((h) => (
                  <li key={`${h.accion}-${h.ocurrido_en}`} className="flex flex-col gap-1 py-2 sm:flex-row sm:justify-between">
                    <span>
                      {h.accion === 'cerrar' ? `Versión ${h.version} cerrada por ${pesos(h.total)}` : `Reabierto: ${h.motivo}`}
                      <span className="block text-xs text-suave">
                        {fechaHora(h.ocurrido_en)} · {h.actor_nombre}
                      </span>
                    </span>
                    {h.accion === 'cerrar' && (
                      <Link
                        href={`/presupuesto/consolidado?anio=${anio}&version=${h.version}`}
                        className="text-marca-700 underline"
                      >
                        Ver versión {h.version}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </section>
  );
}
