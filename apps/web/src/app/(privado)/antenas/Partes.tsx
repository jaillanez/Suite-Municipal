import type { Marca } from '@/lib/antenas';

/** Un estado, con su color. */
export function Estado({ marca }: { marca: Marca }) {
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs whitespace-nowrap ${marca.clase}`}>
      {marca.etiqueta}
    </span>
  );
}

export function Dato({ titulo, children }: { titulo: string; children?: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-suave">{titulo}</dt>
      <dd className="break-words">{children || <span className="text-suave">Sin cargar</span>}</dd>
    </div>
  );
}

export function ErrorDeCarga({ mensaje }: { mensaje: string }) {
  return (
    <p role="alert" className="rounded-md border border-borde bg-white p-4 text-sm text-error">
      {mensaje}
    </p>
  );
}

export function Vacio({ children }: { children: React.ReactNode }) {
  return <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">{children}</p>;
}
