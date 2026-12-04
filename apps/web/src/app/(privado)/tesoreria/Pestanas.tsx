'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function Pestanas({ retenciones, configuracion }: { retenciones: boolean; configuracion: boolean }) {
  const ruta = usePathname();
  const pestanas = [
    { ruta: '/tesoreria', etiqueta: 'Órdenes de pago', activa: ruta === '/tesoreria' },
    ...(retenciones
      ? [{ ruta: '/tesoreria/retenciones', etiqueta: 'Retenciones practicadas', activa: ruta === '/tesoreria/retenciones' }]
      : []),
    ...(configuracion
      ? [{ ruta: '/tesoreria/configuracion', etiqueta: 'Configuración', activa: ruta === '/tesoreria/configuracion' }]
      : []),
  ];
  return (
    <nav aria-label="Secciones de Tesorería" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3 print:hidden">
      {pestanas.map((p) => (
        <Link
          key={p.ruta}
          href={p.ruta}
          aria-current={p.activa ? 'page' : undefined}
          className={`rounded-full border px-3 py-1 text-sm ${
            p.activa ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
          }`}
        >
          {p.etiqueta}
        </Link>
      ))}
    </nav>
  );
}
