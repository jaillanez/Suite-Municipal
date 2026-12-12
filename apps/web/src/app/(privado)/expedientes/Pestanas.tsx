'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const PESTANAS = [
  { ruta: '/expedientes', etiqueta: 'Mi bandeja', gestiona: false },
  { ruta: '/expedientes/buscar', etiqueta: 'Buscar', gestiona: false },
  { ruta: '/expedientes/flujos', etiqueta: 'Recorridos de trámites', gestiona: false },
  { ruta: '/expedientes/firma', etiqueta: 'Mi clave de firma', gestiona: false },
  { ruta: '/expedientes/archivo', etiqueta: 'Archivo', gestiona: true },
  { ruta: '/expedientes/oficinas', etiqueta: 'Oficinas e integrantes', gestiona: true },
];

export function Pestanas({ gestiona }: { gestiona: boolean }) {
  const ruta = usePathname();
  return (
    <nav aria-label="Secciones de expedientes" className="mt-4 flex flex-wrap gap-2 border-b border-borde pb-3">
      {PESTANAS.filter((p) => gestiona || !p.gestiona).map((p) => {
        const activa = ruta === p.ruta;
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
