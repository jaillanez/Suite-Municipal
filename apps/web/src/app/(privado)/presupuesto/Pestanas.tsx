'use client';

import Link from 'next/link';
import { usePathname, useSearchParams } from 'next/navigation';

const PESTANAS = [
  { ruta: '/presupuesto', etiqueta: 'Resumen', hacienda: false },
  { ruta: '/presupuesto/necesidades', etiqueta: 'Necesidades', hacienda: false },
  { ruta: '/presupuesto/proyeccion', etiqueta: 'Proyección por sector', hacienda: false },
  { ruta: '/presupuesto/consolidado', etiqueta: 'Consolidado y cierre', hacienda: true },
  { ruta: '/presupuesto/configuracion', etiqueta: 'Configuración', hacienda: true },
];

export function Pestanas({ hacienda }: { hacienda: boolean }) {
  const ruta = usePathname();
  const anio = useSearchParams().get('anio');
  const sufijo = anio ? `?anio=${encodeURIComponent(anio)}` : '';
  return (
    <nav aria-label="Secciones del presupuesto" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3">
      {PESTANAS.filter((p) => hacienda || !p.hacienda).map((p) => {
        const activa = ruta === p.ruta;
        return (
          <Link
            key={p.ruta}
            href={`${p.ruta}${sufijo}`}
            aria-current={activa ? 'page' : undefined}
            className={`rounded-full border px-3 py-1 text-sm ${
              activa ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
            }`}
          >
            {p.etiqueta}
          </Link>
        );
      })}
    </nav>
  );
}
