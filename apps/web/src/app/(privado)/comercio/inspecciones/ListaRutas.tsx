import Link from 'next/link';

import { claseRuta, type RutaFilaApi } from '@/lib/comercio';
import { fechaCalendario } from '@/lib/fechas';

export function ListaRutas({ rutas }: { rutas: RutaFilaApi[] }) {
  return (
    <ul className="divide-y divide-borde">
      {rutas.map((r) => (
        <li key={r.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0">
          <div className="min-w-0">
            <Link
              href={`/comercio/inspecciones/rutas/${r.id}`}
              prefetch={false}
              className="font-medium text-marca-700 underline"
            >
              {r.nombre}
            </Link>
            <p className="text-suave">
              {fechaCalendario(r.fecha)} · {r.inspector || 'Sin inspector'}
            </p>
          </div>
          <div className="sm:text-right">
            <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${claseRuta(r.estado)}`}>
              {r.estado_etiqueta}
            </span>
            <p className="text-suave">
              {r.marcadas} de {r.paradas} hechas
            </p>
          </div>
        </li>
      ))}
    </ul>
  );
}
