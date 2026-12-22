'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function Pestanas({
  fondos,
  retenciones,
  configuracion,
}: {
  fondos: boolean;
  retenciones: boolean;
  configuracion: boolean;
}) {
  const ruta = usePathname();
  const pestanas = [
    { ruta: '/tesoreria', etiqueta: 'Órdenes de pago', activa: ruta === '/tesoreria' },
    ...(fondos
      ? [
          { ruta: '/tesoreria/caja', etiqueta: 'Caja', activa: ruta.startsWith('/tesoreria/caja') },
          { ruta: '/tesoreria/bancos', etiqueta: 'Bancos', activa: ruta.startsWith('/tesoreria/bancos') },
          {
            ruta: '/tesoreria/conciliaciones',
            etiqueta: 'Conciliaciones',
            activa: ruta.startsWith('/tesoreria/conciliaciones'),
          },
          { ruta: '/tesoreria/parte', etiqueta: 'Parte diario', activa: ruta.startsWith('/tesoreria/parte') },
          { ruta: '/tesoreria/tarjetas', etiqueta: 'Tarjetas', activa: ruta.startsWith('/tesoreria/tarjetas') },
          {
            ruta: '/tesoreria/colectores',
            etiqueta: 'Colectores',
            activa: ruta.startsWith('/tesoreria/colectores'),
          },
          { ruta: '/tesoreria/correo', etiqueta: 'Liquidaciones por correo', activa: ruta.startsWith('/tesoreria/correo') },
          {
            ruta: '/tesoreria/diferencias',
            etiqueta: 'Diferencias',
            activa: ruta.startsWith('/tesoreria/diferencias'),
          },
          { ruta: '/tesoreria/comisiones', etiqueta: 'Comisiones', activa: ruta.startsWith('/tesoreria/comisiones') },
        ]
      : []),
    ...(retenciones
      ? [{ ruta: '/tesoreria/retenciones', etiqueta: 'Retenciones', activa: ruta.startsWith('/tesoreria/retenciones') }]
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
