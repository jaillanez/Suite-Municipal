'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

/** Rentas y Comercio comparten las fichas: cada una las abre dentro de su sección. */
export function useBase(): string {
  return usePathname().startsWith('/comercio') ? '/comercio/contribuyentes' : '/rentas/contribuyentes';
}

/** Enlace a una ficha del registro; `a` va sin la sección, por ejemplo «personas/…». */
export function EnlaceRegistro({ a, ...resto }: { a: string } & Omit<React.ComponentProps<typeof Link>, 'href'>) {
  const base = useBase();
  return <Link prefetch={false} {...resto} href={a ? `${base}/${a}` : base} />;
}
