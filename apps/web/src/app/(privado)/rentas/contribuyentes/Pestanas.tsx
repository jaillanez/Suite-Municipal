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

/** `base`: la ficha, sin la sección. Va en la dirección, así al volver atrás queda la misma pestaña. */
export function Pestanas({ base, pestanas, actual }: { base: string; pestanas: Pestana[]; actual: string }) {
  return (
    <nav aria-label="Secciones de la ficha" className="grid grid-cols-2 gap-x-2 border-b border-borde text-sm sm:flex sm:flex-wrap">
      {pestanas.map((p) => (
        <EnlaceRegistro
          key={p.clave}
          a={`${base}?ver=${p.clave}`}
          replace
          scroll={false}
          aria-current={p.clave === actual ? 'page' : undefined}
          className={`-mb-px flex items-center justify-between gap-2 border-b-2 px-2 py-2.5 sm:px-3 ${
            p.clave === actual
              ? 'border-marca-600 font-medium text-marca-700'
              : 'border-transparent text-suave hover:border-borde hover:text-inherit'
          }`}
        >
          {p.titulo}
          {p.cantidad !== undefined && (
            <span className="rounded-full border border-borde bg-white px-2 text-xs tabular-nums">{p.cantidad}</span>
          )}
        </EnlaceRegistro>
      ))}
    </nav>
  );
}
