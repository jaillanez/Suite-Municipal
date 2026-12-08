'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const PESTANAS = [
  { ruta: '/contabilidad/partidas', etiqueta: 'Plan de cuentas' },
  { ruta: '/contabilidad/clasificadores', etiqueta: 'Objetos del gasto y sectores' },
  { ruta: '/contabilidad/cuentas-patrimoniales', etiqueta: 'Cuentas patrimoniales' },
  { ruta: '/contabilidad/diario', etiqueta: 'Libro diario' },
  { ruta: '/contabilidad/mayor', etiqueta: 'Libro mayor' },
  { ruta: '/contabilidad/balance', etiqueta: 'Sumas y saldos' },
  { ruta: '/contabilidad/desde-tesoreria', etiqueta: 'Asientos de Tesorería' },
];

export function Pestanas() {
  const ruta = usePathname();
  return (
    <nav aria-label="Secciones de contabilidad" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3">
      {PESTANAS.map((p) => {
        const activa = ruta === p.ruta || ruta.startsWith(`${p.ruta}/`);
        return (
          <Link
            key={p.ruta}
            href={p.ruta}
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
