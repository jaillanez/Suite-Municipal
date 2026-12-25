import { CLASE_BOTON_SECUNDARIO } from '@/lib/clases';

/** Anterior y siguiente de una lista larga. */
export function Paginas({
  pagina,
  total,
  porPagina,
  alCambiar,
  ocupado = false,
}: {
  pagina: number;
  total: number;
  porPagina: number;
  alCambiar: (pagina: number) => void;
  ocupado?: boolean;
}) {
  const ultima = Math.max(1, Math.ceil(total / porPagina));
  if (ultima === 1) return null;
  return (
    <nav aria-label="Páginas" className="mt-4 flex items-center justify-between gap-3 text-sm">
      <button
        type="button"
        disabled={ocupado || pagina <= 1}
        onClick={() => alCambiar(pagina - 1)}
        className={`${CLASE_BOTON_SECUNDARIO} disabled:opacity-50`}
      >
        Anterior
      </button>
      <span>
        Página {pagina} de {ultima}
      </span>
      <button
        type="button"
        disabled={ocupado || pagina >= ultima}
        onClick={() => alCambiar(pagina + 1)}
        className={`${CLASE_BOTON_SECUNDARIO} disabled:opacity-50`}
      >
        Siguiente
      </button>
    </nav>
  );
}
