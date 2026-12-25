import Link from 'next/link';

export interface Pestana {
  clave: string;
  titulo: string;
  /** Sin cantidad si no es una lista. */
  cantidad?: number;
}

/** La pestaña pedida en la dirección, o la primera si no existe. */
export function elegida(pestanas: Pestana[], ver: string | string[] | undefined): string {
  return pestanas.some((p) => p.clave === ver) ? String(ver) : (pestanas[0]?.clave ?? '');
}

/** Las secciones de una ficha. Van en la dirección, así al volver atrás queda la misma. */
export function Pestanas({ base, pestanas, actual }: { base: string; pestanas: Pestana[]; actual: string }) {
  return (
    <nav aria-label="Secciones" className="flex gap-x-1 overflow-x-auto border-b border-borde text-sm">
      {pestanas.map((p) => (
        <Link
          key={p.clave}
          href={`${base}?ver=${p.clave}`}
          replace
          scroll={false}
          aria-current={p.clave === actual ? 'page' : undefined}
          className={`flex shrink-0 items-center gap-2 border-b-2 px-2 py-2.5 sm:px-3 ${
            p.clave === actual
              ? 'border-marca-600 font-medium text-marca-700'
              : 'border-transparent text-suave hover:border-borde hover:text-inherit'
          }`}
        >
          {p.titulo}
          {p.cantidad !== undefined && (
            <span className="rounded-full border border-borde bg-white px-2 text-xs tabular-nums">{p.cantidad}</span>
          )}
        </Link>
      ))}
    </nav>
  );
}
