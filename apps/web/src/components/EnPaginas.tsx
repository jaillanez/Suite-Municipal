'use client';

import { Children, useState } from 'react';

import { Paginas } from './Paginas';

/** Una lista ya cargada, de a pocos renglones. */
export function EnPaginas({
  porPagina,
  className,
  children,
}: {
  porPagina: number;
  className?: string;
  children: React.ReactNode;
}) {
  const [pagina, setPagina] = useState(1);
  const filas = Children.toArray(children);
  const actual = Math.min(pagina, Math.max(1, Math.ceil(filas.length / porPagina)));
  return (
    <>
      <ul className={className}>{filas.slice((actual - 1) * porPagina, actual * porPagina)}</ul>
      <Paginas pagina={actual} total={filas.length} porPagina={porPagina} alCambiar={setPagina} />
    </>
  );
}
