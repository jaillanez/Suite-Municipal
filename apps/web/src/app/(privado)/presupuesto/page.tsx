import { ClipboardList, Table2 } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { llamarApi } from '@/lib/api';
import {
  claseEstado,
  type ConsolidadoApi,
  ejercicioElegido,
  type NecesidadApi,
  pesos,
  porcentaje,
  type ProyeccionApi,
} from '@/lib/presupuesto';

import { accesoPresupuesto, mensajeError, type Parametros, parametro } from './datos';
import { SelectorEjercicio } from './SelectorEjercicio';

export const metadata: Metadata = { title: 'Presupuesto' };

export default async function ResumenPresupuesto({ searchParams }: { searchParams: Promise<Parametros> }) {
  const [resultado, p] = await Promise.all([accesoPresupuesto(), searchParams]);
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!acceso.hacienda && acceso.sectores.length === 0) return null;
  const ejercicio = ejercicioElegido(acceso.ejercicios, parametro(p, 'anio', 4));

  if (!ejercicio) {
    return (
      <div className="rounded-lg border border-borde bg-white p-4">
        <p className="font-medium">Todavía no hay un ejercicio abierto.</p>
        {acceso.hacienda ? (
          <p className="mt-1 text-sm text-suave">
            Abrilo desde{' '}
            <Link href="/presupuesto/configuracion" className="text-marca-700 underline">
              Configuración
            </Link>{' '}
            indicando el año y la pauta general. Después habilitá a los responsables de cada sector.
          </p>
        ) : (
          <p className="mt-1 text-sm text-suave">Cuando Hacienda abra el ejercicio, vas a poder cargar tus necesidades.</p>
        )}
      </div>
    );
  }
  const anio = ejercicio.anio;
  const consulta = `?anio=${anio}`;

  return (
    <div className="space-y-5">
      <SelectorEjercicio ejercicios={acceso.ejercicios} elegido={ejercicio} />
      {acceso.hacienda ? (
        <ResumenHacienda anio={anio} consulta={consulta} />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {acceso.sectores.map((s) => (
            <ResumenSector key={s.codigo} anio={anio} sector={s.codigo} consulta={consulta} />
          ))}
        </div>
      )}
      <section className="rounded-lg border border-borde bg-white p-4 text-sm" aria-labelledby="t-como">
        <h2 id="t-como" className="font-semibold">
          Cómo funciona
        </h2>
        <ol className="mt-2 list-decimal space-y-1 pl-5 text-suave">
          <li>El sector carga cada necesidad (un pedido por requerimiento) y la envía a Hacienda.</li>
          <li>Hacienda la aprueba asignándole una partida, o la devuelve explicando qué corregir.</li>
          <li>
            Cada partida del sector parte del crédito vigente {anio - 1} con la pauta general, más las necesidades
            aprobadas. El sector puede reemplazar esa base por un monto propio justificado.
          </li>
          <li>El sector envía su proyección; Hacienda la aprueba o la devuelve.</li>
          <li>Hacienda consolida, cierra y guarda una versión del anteproyecto.</li>
        </ol>
        <p className="mt-2 text-suave">Cargar una necesidad no autoriza el gasto: es información para formular el presupuesto.</p>
      </section>
    </div>
  );
}

async function ResumenSector({ anio, sector, consulta }: { anio: number; sector: string; consulta: string }) {
  let vista: ProyeccionApi | null = null;
  let necesidades: NecesidadApi[] = [];
  let error: string | null = null;
  try {
    [vista, necesidades] = await Promise.all([
      llamarApi<ProyeccionApi>(`/api/v1/presupuesto/ejercicios/${anio}/proyeccion/${encodeURIComponent(sector)}`),
      llamarApi<NecesidadApi[]>(`/api/v1/presupuesto/ejercicios/${anio}/necesidades?sector=${encodeURIComponent(sector)}`),
    ]);
  } catch (e) {
    error = mensajeError(e, 'No pudimos cargar el resumen del sector.');
  }
  if (error || !vista) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {error}
      </p>
    );
  }
  const cuenta = (estado: string) => necesidades.filter((n) => n.estado === estado).length;
  return (
    <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby={`t-${sector}`}>
      <h2 id={`t-${sector}`} className="flex flex-wrap items-center gap-2 font-semibold">
        {vista.sector_nombre}
        <span className={claseEstado(vista.estado)}>{vista.estado_etiqueta}</span>
      </h2>
      {vista.estado === 'devuelta' && vista.observacion_hacienda && (
        <p className="mt-2 rounded-md bg-red-50 p-2 text-sm text-error">Hacienda pide: {vista.observacion_hacienda}</p>
      )}
      <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
        <div className="rounded-md bg-fondo p-2">
          <dt className="text-xs text-suave">Proyección del sector</dt>
          <dd className="font-semibold">{pesos(vista.total)}</dd>
        </div>
        <div className="rounded-md bg-fondo p-2">
          <dt className="text-xs text-suave">Partidas a revisar</dt>
          <dd className="font-semibold">{vista.lineas.length}</dd>
        </div>
        <div className="rounded-md bg-fondo p-2">
          <dt className="text-xs text-suave">Necesidades en borrador o devueltas</dt>
          <dd className="font-semibold">{cuenta('borrador') + cuenta('devuelta')}</dd>
        </div>
        <div className="rounded-md bg-fondo p-2">
          <dt className="text-xs text-suave">Enviadas / aprobadas</dt>
          <dd className="font-semibold">
            {cuenta('enviada')} / {cuenta('aprobada')}
          </dd>
        </div>
      </dl>
      <div className="mt-3 flex flex-wrap gap-2">
        <Link
          href={`/presupuesto/necesidades${consulta}`}
          className="inline-flex items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
        >
          <ClipboardList aria-hidden className="size-4" />
          Cargar necesidades
        </Link>
        <Link
          href={`/presupuesto/proyeccion${consulta}&sector=${encodeURIComponent(sector)}`}
          className="inline-flex items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
        >
          <Table2 aria-hidden className="size-4" />
          Revisar proyección
        </Link>
      </div>
    </section>
  );
}

async function ResumenHacienda({ anio, consulta }: { anio: number; consulta: string }) {
  let datos: ConsolidadoApi | null = null;
  let error: string | null = null;
  try {
    datos = await llamarApi<ConsolidadoApi>(`/api/v1/presupuesto/ejercicios/${anio}/consolidado`);
  } catch (e) {
    error = mensajeError(e, 'No pudimos cargar el avance.');
  }
  if (error || !datos) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {error}
      </p>
    );
  }
  const pendientes = datos.sectores.reduce((n, s) => n + s.necesidades_pendientes, 0);
  const enviadas = datos.sectores.filter((s) => s.estado === 'enviada').length;
  const aprobadas = datos.sectores.filter((s) => s.estado === 'aprobada').length;
  return (
    <>
      <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-borde bg-white p-3">
          <dt className="text-xs text-suave">Anteproyecto {anio}</dt>
          <dd className="text-lg font-semibold">{pesos(datos.total_proyectado)}</dd>
          <dd className="text-xs text-suave">
            {porcentaje(datos.variacion)} contra el crédito vigente {anio - 1}
          </dd>
        </div>
        <div className="rounded-lg border border-borde bg-white p-3">
          <dt className="text-xs text-suave">Necesidades para revisar</dt>
          <dd className="text-lg font-semibold">{pendientes}</dd>
        </div>
        <div className="rounded-lg border border-borde bg-white p-3">
          <dt className="text-xs text-suave">Proyecciones para revisar</dt>
          <dd className="text-lg font-semibold">{enviadas}</dd>
        </div>
        <div className="rounded-lg border border-borde bg-white p-3">
          <dt className="text-xs text-suave">Sectores aprobados</dt>
          <dd className="text-lg font-semibold">
            {aprobadas} de {datos.sectores.length}
          </dd>
        </div>
      </dl>
      <section className="rounded-lg border border-borde bg-white" aria-labelledby="t-avance">
        <h2 id="t-avance" className="border-b border-borde p-4 font-semibold">
          Avance por sector
        </h2>
        <ul className="divide-y divide-borde">
          {datos.sectores.map((s) => (
            <li key={s.codigo} className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="flex flex-wrap items-center gap-2 font-medium">
                  {s.nombre}
                  <span className={claseEstado(s.estado)}>{s.estado_etiqueta}</span>
                  {s.necesidades_pendientes > 0 && (
                    <span className="rounded bg-marca-50 px-2 py-0.5 text-xs text-marca-700">
                      {s.necesidades_pendientes} necesidades para revisar
                    </span>
                  )}
                </p>
                <p className="text-sm text-suave">Proyección: {pesos(s.proyectado)}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                {s.necesidades_pendientes > 0 && (
                  <Link
                    href={`/presupuesto/necesidades${consulta}&sector=${s.codigo}&estado=enviada`}
                    className="rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo"
                  >
                    Revisar necesidades<span className="sr-only"> de {s.nombre}</span>
                  </Link>
                )}
                <Link
                  href={`/presupuesto/proyeccion${consulta}&sector=${s.codigo}`}
                  className="rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo"
                >
                  Ver proyección<span className="sr-only"> de {s.nombre}</span>
                </Link>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
