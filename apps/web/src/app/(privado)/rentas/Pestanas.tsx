'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const PESTANAS = [
  { ruta: '/rentas', etiqueta: 'Calculadora' },
  { ruta: '/rentas/liquidaciones', etiqueta: 'Liquidaciones' },
  { ruta: '/rentas/contribuyentes', etiqueta: 'Contribuyentes' },
  { ruta: '/antenas', etiqueta: 'Antenas' },
  { ruta: '/rentas/valores', etiqueta: 'Valores de la OTA' },
  { ruta: '/rentas/configuracion', etiqueta: 'Configuración' },
];

export function Pestanas({ contribuyentes, antenas }: { contribuyentes: boolean; antenas: boolean }) {
  const ruta = usePathname();
  return (
    <nav aria-label="Secciones de Rentas" className="mt-4 flex print:hidden flex-wrap gap-2 border-b border-borde pb-3">
      {PESTANAS.filter(
        (p) => (contribuyentes || p.ruta !== '/rentas/contribuyentes') && (antenas || p.ruta !== '/antenas'),
      ).map((p) => {
        const activa = p.ruta === '/rentas' ? ruta === p.ruta : ruta.startsWith(p.ruta);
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
