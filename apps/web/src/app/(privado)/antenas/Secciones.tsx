'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function Secciones({ emite, configura, titulo }: { emite: boolean; configura: boolean; titulo: boolean }) {
  const ruta = usePathname();
  const en = (...rutas: string[]) => rutas.some((r) => ruta === r || ruta.startsWith(`${r}/`));
  const contribuyentes = en('/antenas/contribuyentes', '/antenas/planes', '/antenas/boletas');
  const otras = [
    {
      ruta: '/antenas/contribuyentes',
      etiqueta: 'Contribuyentes',
      activa: contribuyentes,
    },
    ...(emite
      ? [
          {
            ruta: '/antenas/anual',
            etiqueta: 'Inspección anual',
            activa: en('/antenas/anual'),
          },
        ]
      : []),
    ...(configura
      ? [
          {
            ruta: '/antenas/configuracion',
            etiqueta: 'Configuración',
            activa: en('/antenas/configuracion'),
          },
        ]
      : []),
  ];
  const todas = [
    {
      ruta: '/antenas',
      etiqueta: 'Listado',
      activa: !otras.some((o) => o.activa),
    },
    ...otras,
  ];
  return (
    <nav
      aria-label="Secciones de Antenas"
      className={`${titulo ? 'sm:mt-4' : 'mt-4'} flex items-center gap-2 overflow-x-auto border-b border-borde pb-3`}
    >
      {titulo && (
        <>
          <Link href="/rentas" className="text-sm text-marca-700 underline sm:hidden">
            <span className="sr-only">Volver a </span>Rentas
          </Link>
          <h2 className="mr-1 text-lg font-semibold">Antenas</h2>
        </>
      )}
      {todas.map((p) => (
        <Link
          key={p.ruta}
          href={p.ruta}
          aria-current={p.activa ? 'page' : undefined}
          className={`shrink-0 rounded-full border px-3 py-1 text-sm ${
            p.activa ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
          }`}
        >
          {p.etiqueta}
        </Link>
      ))}
    </nav>
  );
}
