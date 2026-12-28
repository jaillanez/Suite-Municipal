"use client";

import { Children, useState } from "react";

import { CLASE_BOTON_SECUNDARIO } from "@/components/Modal";

/** Muestra los hijos de a pocos, con Anterior y Siguiente. */
export function Paginado({
  nombre,
  porPagina = 4,
  children,
}: {
  nombre: string;
  porPagina?: number;
  children: React.ReactNode;
}) {
  const items = Children.toArray(children);
  const paginas = Math.max(1, Math.ceil(items.length / porPagina));
  const [elegida, setElegida] = useState(0);
  // Al conciliar, la lista se acorta: si la página ya no existe, va la última.
  const pagina = Math.min(elegida, paginas - 1);
  return (
    <>
      <ul className="mt-3 space-y-2">
        {items.slice(pagina * porPagina, (pagina + 1) * porPagina)}
      </ul>
      {paginas > 1 && (
        <nav
          aria-label={`Páginas de ${nombre}`}
          className="mt-3 flex items-center justify-between gap-2"
        >
          <button
            type="button"
            className={CLASE_BOTON_SECUNDARIO}
            disabled={pagina === 0}
            onClick={() => setElegida(pagina - 1)}
          >
            Anterior
          </button>
          <span>
            Página {pagina + 1} de {paginas}
          </span>
          <button
            type="button"
            className={CLASE_BOTON_SECUNDARIO}
            disabled={pagina + 1 >= paginas}
            onClick={() => setElegida(pagina + 1)}
          >
            Siguiente
          </button>
        </nav>
      )}
    </>
  );
}
