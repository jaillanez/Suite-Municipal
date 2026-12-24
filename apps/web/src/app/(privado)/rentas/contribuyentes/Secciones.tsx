'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const RAIZ = '/rentas/contribuyentes';
const SECCIONES = [
  { ruta: RAIZ, etiqueta: 'Buscar' },
  { ruta: `${RAIZ}/planes`, etiqueta: 'Planes de pago' },
  { ruta: `${RAIZ}/informes`, etiqueta: 'Informes subidos' },
];

export function Secciones() {
  const ruta = usePathname();
  return (
    <nav aria-label="Secciones de Contribuyentes" className="flex flex-wrap gap-4 text-sm print:hidden">
      {SECCIONES.map((s) => (
        <Link
          key={s.ruta}
          href={s.ruta}
          aria-current={ruta === s.ruta ? 'page' : undefined}
          className={ruta === s.ruta ? 'border-b-2 border-marca-600 pb-1 font-medium text-marca-700' : 'pb-1 underline'}
        >
          {s.etiqueta}
        </Link>
      ))}
    </nav>
  );
}
