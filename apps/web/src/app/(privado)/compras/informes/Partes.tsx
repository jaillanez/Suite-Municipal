import Link from 'next/link';

import { CampoFecha } from '@/components/CampoFecha';
import { consultaInforme, type FiltrosInforme, type RubroApi } from '@/lib/compras';
import type { OficinaApi } from '@/lib/expedientes';

const CAMPO = 'mt-1 w-full rounded-md border border-borde bg-white px-3 py-2';

/** Los dos informes generales. Al cambiar de uno a otro se conserva el período. */
export function Informes({ actual, filtros }: { actual: 'gasto' | 'demoras'; filtros: FiltrosInforme }) {
  const { desde, hasta, oficina } = filtros;
  const opciones = [
    { clave: 'gasto', ruta: '/compras/informes', etiqueta: 'Cuánto se gastó' },
    { clave: 'demoras', ruta: '/compras/informes/demoras', etiqueta: 'Cuánto se tarda' },
  ];
  return (
    <nav aria-label="Informes" className="flex flex-wrap gap-4 text-sm">
      {opciones.map((o) => (
        <Link
          key={o.clave}
          href={`${o.ruta}${consultaInforme({ desde, hasta, oficina })}`}
          aria-current={o.clave === actual ? 'page' : undefined}
          className={o.clave === actual ? 'font-semibold' : 'text-marca-700 underline'}
        >
          {o.etiqueta}
        </Link>
      ))}
    </nav>
  );
}

export function Filtros({
  filtros,
  desde,
  hasta,
  oficinas,
  rubros,
  ocultos = {},
}: {
  filtros: FiltrosInforme;
  desde: string;
  hasta: string;
  oficinas: OficinaApi[];
  /** Sin rubros, el informe no filtra por rubro. */
  rubros?: RubroApi[];
  ocultos?: Record<string, string>;
}) {
  return (
    <form aria-label="Filtros del informe" className="rounded-lg border border-borde bg-white p-4">
      {Object.entries(ocultos).map(([n, v]) => (
        <input key={n} type="hidden" name={n} value={v} />
      ))}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label htmlFor="i-desde" className="block text-sm font-medium">
            Desde
          </label>
          <CampoFecha id="i-desde" name="desde" defaultValue={desde} className={CAMPO} />
        </div>
        <div>
          <label htmlFor="i-hasta" className="block text-sm font-medium">
            Hasta
          </label>
          <CampoFecha id="i-hasta" name="hasta" defaultValue={hasta} className={CAMPO} />
        </div>
        <div>
          <label htmlFor="i-oficina" className="block text-sm font-medium">
            Oficina que pide
          </label>
          <select id="i-oficina" name="oficina" defaultValue={filtros.oficina} className={CAMPO}>
            <option value="">Todas</option>
            {oficinas.map((o) => (
              <option key={o.codigo} value={o.codigo}>
                {o.nombre}
              </option>
            ))}
          </select>
        </div>
        {rubros && (
          <div>
            <label htmlFor="i-rubro" className="block text-sm font-medium">
              Rubro
            </label>
            <select id="i-rubro" name="rubro" defaultValue={filtros.rubro} className={CAMPO}>
              <option value="">Todos</option>
              {rubros.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.nombre}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>
      <button type="submit" className="mt-3 rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
        Ver
      </button>
    </form>
  );
}

export function Problema({ mensaje }: { mensaje: string }) {
  return (
    <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
      {mensaje}
    </p>
  );
}

export function Vacio({ children }: { children: React.ReactNode }) {
  return <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">{children}</p>;
}
