import Link from 'next/link';

import { EnlaceRegistro } from './EnlaceRegistro';

export interface Pestana {
  clave: string;
  titulo: string;
  /** Sin cantidad si no es una lista. */
  cantidad?: number;
}

/** La pestaña pedida en la dirección, o la primera si no existe. */
export function elegida(pestanas: Pestana[], ver: string | string[] | undefined, inicial = pestanas[0]?.clave ?? ''): string {
  return pestanas.some((p) => p.clave === ver) ? String(ver) : inicial;
}

/**
 * `base`: una ficha del registro, sin la sección, o una dirección completa si empieza con «/».
 * Va en la dirección, así al volver atrás queda la misma pestaña.
 */
export function Pestanas({
  base,
  pestanas,
  actual,
  nombre = 'Secciones de la ficha',
}: {
  base: string;
  pestanas: Pestana[];
  actual: string;
  nombre?: string;
}) {
  return (
    <nav aria-label={nombre} className="grid grid-cols-2 gap-x-2 border-b border-borde text-sm sm:flex sm:flex-wrap">
      {pestanas.map((p) => {
        const direccion = `${base}?ver=${p.clave}`;
        const propiedades = {
          replace: true,
          scroll: false,
          'aria-current': p.clave === actual ? ('page' as const) : undefined,
          className: `-mb-px flex items-center justify-between gap-2 border-b-2 px-2 py-2.5 sm:px-3 ${
            p.clave === actual
              ? 'border-marca-600 font-medium text-marca-700'
              : 'border-transparent text-suave hover:border-borde hover:text-inherit'
          }`,
          children: (
            <>
              {p.titulo}
              {p.cantidad !== undefined && (
                <span className="rounded-full border border-borde bg-white px-2 text-xs tabular-nums">{p.cantidad}</span>
              )}
            </>
          ),
        };
        return base.startsWith('/') ? (
          <Link key={p.clave} href={direccion} prefetch={false} {...propiedades} />
        ) : (
          <EnlaceRegistro key={p.clave} a={direccion} {...propiedades} />
        );
      })}
    </nav>
  );
}
