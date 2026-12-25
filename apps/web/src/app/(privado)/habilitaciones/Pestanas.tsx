'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function Pestanas({ opera }: { opera: boolean }) {
  const ruta = usePathname();
  const esHabilitacion = /^\/habilitaciones\/[0-9a-f-]{36}/.test(ruta);
  const esSolicitud = /^\/habilitaciones\/solicitudes\/[0-9a-f-]{36}/.test(ruta);
  const pestanas = [
    { ruta: '/habilitaciones', etiqueta: 'Emitidas', activa: ruta === '/habilitaciones' || esHabilitacion },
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
    <nav aria-label="Secciones de Habilitaciones" className="mt-4 flex flex-wrap gap-4 text-sm print:hidden">
      {pestanas.map((p) => (
        <Link
          key={p.ruta}
          href={p.ruta}
          aria-current={p.activa ? 'page' : undefined}
          className={p.activa ? 'border-b-2 border-marca-600 pb-1 font-medium text-marca-700' : 'pb-1 underline'}
        >
          {p.etiqueta}
        </Link>
      ))}
    </nav>
  );
}
