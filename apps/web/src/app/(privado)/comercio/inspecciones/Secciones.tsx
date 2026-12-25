'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const BASE = '/comercio/inspecciones';
const SECCIONES = [
  { ruta: BASE, etiqueta: 'Pendientes y hechas' },
  { ruta: `${BASE}/rutas`, etiqueta: 'Rutas' },
  { ruta: `${BASE}/resultados`, etiqueta: 'Resultados' },
  { ruta: `${BASE}/inspectores`, etiqueta: 'Inspectores' },
];

export function Secciones() {
  const ruta = usePathname();
  return (
    <nav aria-label="Secciones de Inspecciones" className="flex flex-wrap gap-4 text-sm print:hidden">
      {SECCIONES.map((s) => {
        const activa = s.ruta === BASE ? ruta === BASE : ruta === s.ruta || ruta.startsWith(`${s.ruta}/`);
        return (
          <Link
            key={s.ruta}
            href={s.ruta}
            aria-current={activa ? 'page' : undefined}
            className={activa ? 'border-b-2 border-marca-600 pb-1 font-medium text-marca-700' : 'pb-1 underline'}
          >
            {s.etiqueta}
          </Link>
        );
      })}
    </nav>
  );
}
