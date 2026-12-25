import { ArrowLeft } from 'lucide-react';
import Link from 'next/link';

export const BOTON =
  'inline-flex items-center justify-center gap-2 rounded-lg bg-marca-600 px-5 py-3 font-medium text-white hover:bg-marca-700 disabled:opacity-60';
export const BOTON_SECUNDARIO =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-marca-600 bg-white px-5 py-3 font-medium text-marca-700 hover:bg-marca-50 disabled:opacity-60';
export const TARJETA = 'rounded-2xl border border-borde bg-white p-5 sm:p-6';

export function Volver({ href = '/mi-cuenta', texto = 'Mi cuenta' }: { href?: string; texto?: string }) {
  return (
    <Link href={href} className="inline-flex items-center gap-1 text-sm text-marca-700 hover:underline">
      <ArrowLeft aria-hidden className="size-4" />
      {texto}
    </Link>
  );
}

export function NoSePudo({ mensaje }: { mensaje: string }) {
  return (
    <div role="alert" className={`mt-4 ${TARJETA}`}>
      <p className="text-error">{mensaje}</p>
      <Link href="/mi-cuenta" className="mt-3 inline-block text-sm text-marca-700 underline">
        Volver a mi cuenta
      </Link>
    </div>
  );
}

export function Etiqueta({ clase, children }: { clase: string; children: React.ReactNode }) {
  return (
    <span className={`inline-block shrink-0 rounded-full border px-3 py-0.5 text-sm font-medium ${clase}`}>
      {children}
    </span>
  );
}
