'use client';

import { useState } from 'react';

import { Paginas } from './Paginas';

/** Muestra de a tantos renglones una lista que ya llegó completa. Con `encabezado` es una tabla. */
export function PorPaginas({
  renglones,
  porPagina = 10,
  encabezado,
  className,
}: {
  renglones: React.ReactNode[];
  porPagina?: number;
  encabezado?: React.ReactNode;
  className?: string;
}) {
  const [pedida, setPagina] = useState(1);
  // La lista puede acortarse con la página abierta.
  const pagina = Math.min(pedida, Math.max(1, Math.ceil(renglones.length / porPagina)));
  const visibles = renglones.slice((pagina - 1) * porPagina, pagina * porPagina);
  return (
    <>
      {encabezado ? (
        <table className={className}>
          {encabezado}
          <tbody>{visibles}</tbody>
        </table>
      ) : (
        <ul className={className}>{visibles}</ul>
      )}
      <Paginas pagina={pagina} total={renglones.length} porPagina={porPagina} alCambiar={setPagina} />
    </>
  );
}
