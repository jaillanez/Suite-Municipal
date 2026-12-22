'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function Pestanas({ configura }: { configura: boolean }) {
  const ruta = usePathname();
  const pestanas = [
    { ruta: '/compras', etiqueta: 'Compras en curso', activa: ruta === '/compras' || ruta.startsWith('/compras/pedidos') },
    { ruta: '/compras/informes', etiqueta: 'Informes', activa: ruta.startsWith('/compras/informes') },
    ...(configura
      ? [{ ruta: '/compras/configuracion', etiqueta: 'Configuración', activa: ruta === '/compras/configuracion' }]
      : []),
  ];
  return (
    <nav aria-label="Secciones de compras" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3">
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
