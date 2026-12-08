'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function Pestanas({ opera }: { opera: boolean }) {
  const ruta = usePathname();
  const esHabilitacion = /^\/habilitaciones\/[0-9a-f-]{36}/.test(ruta);
  const esSolicitud = /^\/habilitaciones\/solicitudes\/[0-9a-f-]{36}/.test(ruta);
  const pestanas = [
    { ruta: '/habilitaciones', etiqueta: 'Habilitaciones', activa: ruta === '/habilitaciones' || esHabilitacion },
    { ruta: '/habilitaciones/solicitudes', etiqueta: 'Solicitudes', activa: ruta === '/habilitaciones/solicitudes' || esSolicitud },
    ...(opera
      ? [
          {
            ruta: '/habilitaciones/solicitudes/nueva',
            etiqueta: 'Cargar solicitud',
            activa: ruta === '/habilitaciones/solicitudes/nueva',
          },
        ]
      : []),
    { ruta: '/habilitaciones/configuracion', etiqueta: 'Configuración', activa: ruta === '/habilitaciones/configuracion' },
  ];
  return (
    <nav aria-label="Secciones de Habilitaciones" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3 print:hidden">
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
