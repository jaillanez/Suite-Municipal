import type { Metadata } from 'next';
import Link from 'next/link';

import type { PanelApi } from '@/lib/comercio';

import { accesoHabilitaciones, leer } from '../../habilitaciones/datos';
import { CAJA } from '../../rentas/contribuyentes/Listas';
import { Problema } from '../../rentas/contribuyentes/Problema';

export const metadata: Metadata = { title: 'Resumen · Comercio' };

function Numero({ ruta, etiqueta, cantidad }: { ruta: string; etiqueta: string; cantidad: number }) {
  return (
    <Link href={ruta} prefetch={false} className={`${CAJA} block hover:border-marca-600`}>
      <span className="block text-2xl font-semibold">{cantidad.toLocaleString('es-AR')}</span>
      <span className="block text-sm text-suave">{etiqueta}</span>
    </Link>
  );
}

export default async function Resumen() {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const r = await leer<PanelApi>('/api/v1/habilitaciones/panel', 'No pudimos cargar el resumen.');
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const p = r.datos;
  return (
    <div className="space-y-6">
      <section aria-labelledby="t-hoy">
        <h2 id="t-hoy" className="font-semibold">
          Para atender
        </h2>
        <div className="mt-2 grid grid-cols-2 gap-3 lg:grid-cols-5">
          <Numero ruta="/habilitaciones/solicitudes?abiertas=1" etiqueta="Solicitudes abiertas" cantidad={p.solicitudes_abiertas} />
          <Numero ruta="/comercio/inspecciones" etiqueta="Esperan inspección" cantidad={p.inspecciones_pendientes} />
          <Numero ruta="/habilitaciones" etiqueta="Listas para la definitiva" cantidad={p.listas_definitiva} />
          <Numero ruta="/habilitaciones" etiqueta="Por vencer" cantidad={p.por_vencer} />
          <Numero ruta="/habilitaciones?estado=VENCIDA" etiqueta="Vencidas" cantidad={p.vencidas} />
        </div>
      </section>
      <section aria-labelledby="t-etapas" className={CAJA}>
        <h2 id="t-etapas" className="font-semibold">
          Solicitudes por estado
        </h2>
        <ul className="mt-2 divide-y divide-borde text-sm">
          {p.solicitudes.map((s) => (
            <li key={s.estado} className="flex justify-between gap-3 py-2">
              <Link
                href={`/habilitaciones/solicitudes?estado=${s.estado}`}
                prefetch={false}
                className="text-marca-700 underline"
              >
                {s.etiqueta}
              </Link>
              <span className="font-medium">{s.cantidad}</span>
            </li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="t-general">
        <h2 id="t-general" className="font-semibold">
          En general
        </h2>
        <div className="mt-2 grid grid-cols-2 gap-3 lg:grid-cols-3">
          <Numero ruta="/habilitaciones?todas=1" etiqueta="Habilitaciones vigentes" cantidad={p.vigentes} />
          <Numero ruta="/comercio/inspecciones" etiqueta="Inspecciones de este mes" cantidad={p.inspecciones_mes} />
          <Numero ruta="/comercio/padron" etiqueta="Comercios en el padrón" cantidad={p.padron} />
          <Numero ruta="/comercio/padron?ver=investigar" etiqueta="Comercios a investigar" cantidad={p.a_investigar} />
        </div>
      </section>
    </div>
  );
}
