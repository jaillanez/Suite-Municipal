'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const REGISTRO = '/comercio/contribuyentes';

export function Pestanas({ ve }: { ve: { registro: boolean; habilitaciones: boolean; declaraciones: boolean; inspector: boolean } }) {
  const ruta = usePathname();
  const en = (...rutas: string[]) => rutas.some((r) => ruta === r || ruta.startsWith(`${r}/`));
  const fichaDeComercio = en(`${REGISTRO}/comercios`);
  const pestanas = [
    ...(ve.habilitaciones ? [{ ruta: '/comercio/resumen', etiqueta: 'Resumen', activa: en('/comercio/resumen') }] : []),
    ...(ve.registro
      ? [
          {
            ruta: '/comercio/propietarios',
            etiqueta: 'Propietarios',
            activa: en('/comercio/propietarios', REGISTRO) && !fichaDeComercio,
          },
          { ruta: '/comercio/comercios', etiqueta: 'Comercios', activa: en('/comercio/comercios') || fichaDeComercio },
        ]
      : []),
    ...(ve.habilitaciones
      ? [
          { ruta: '/habilitaciones', etiqueta: 'Habilitaciones', activa: en('/habilitaciones') },
          { ruta: '/comercio/inspecciones', etiqueta: 'Inspecciones', activa: en('/comercio/inspecciones') },
          { ruta: '/comercio/padron', etiqueta: 'Padrón', activa: en('/comercio/padron') },
          { ruta: '/comercio/callejero', etiqueta: 'Callejero', activa: en('/comercio/callejero') },
        ]
      : []),
    ...(ve.declaraciones ? [{ ruta: '/comercio/ddjj', etiqueta: 'DDJJ', activa: en('/comercio/ddjj') }] : []),
    ...(ve.inspector ? [{ ruta: '/inspector', etiqueta: 'Mi ruta', activa: false }] : []),
  ];
  return (
    <nav aria-label="Secciones de Comercio" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3">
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
