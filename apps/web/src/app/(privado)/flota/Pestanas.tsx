'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function Pestanas({ opera }: { opera: boolean }) {
  const ruta = usePathname();
  const esFicha = /^\/flota\/[0-9a-f-]{36}/.test(ruta);
  const pestanas = [
    { ruta: '/flota', etiqueta: 'Padrón', activa: ruta === '/flota' || esFicha },
    ...(opera ? [{ ruta: '/flota/alta', etiqueta: 'Alta de unidad', activa: ruta === '/flota/alta' }] : []),
    { ruta: '/flota/borradores', etiqueta: 'Borradores', activa: ruta === '/flota/borradores' },
    { ruta: '/flota/pedidos', etiqueta: 'Pedidos de mantenimiento', activa: ruta === '/flota/pedidos' },
    ...(opera ? [{ ruta: '/flota/importar', etiqueta: 'Importar planillas', activa: ruta === '/flota/importar' }] : []),
    { ruta: '/flota/configuracion', etiqueta: 'Configuración', activa: ruta === '/flota/configuracion' },
  ];
  return (
    <nav aria-label="Secciones de Flota" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3 print:hidden">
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
