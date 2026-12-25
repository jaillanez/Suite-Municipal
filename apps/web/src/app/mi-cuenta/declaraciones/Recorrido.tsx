import { Check } from 'lucide-react';
import Link from 'next/link';

import { PASOS_DDJJ, type PasoDdjj } from '@/lib/declaraciones';

/** En qué paso está y a cuáles puede volver. Sin `base`, la declaración todavía no está empezada. */
export function Recorrido({ paso, hasta = 0, base }: { paso: PasoDdjj; hasta?: number; base?: string }) {
  const actual = PASOS_DDJJ.findIndex((p) => p.clave === paso);
  return (
    <nav aria-label="Pasos" className="mt-3">
      <ol className="grid grid-cols-6 gap-1.5">
        {PASOS_DDJJ.map((p, n) => {
          const clase = `block border-t-4 pt-1.5 text-xs ${
            n === actual
              ? 'border-marca-600 font-semibold text-marca-900'
              : n < hasta
                ? 'border-marca-200 text-marca-700'
                : 'border-borde text-suave'
          }`;
          const texto = (
            <>
              <span className="inline-flex items-center gap-1">
                {n + 1}
                {n < Math.min(actual, hasta) && <Check aria-hidden className="size-3" />}
              </span>
              <span className="max-sm:sr-only"> {p.titulo}</span>
            </>
          );
          return (
            <li key={p.clave}>
              {base && n <= hasta && n !== actual ? (
                <Link href={`${base}?paso=${p.clave}`} className={`${clase} hover:underline`}>
                  {texto}
                </Link>
              ) : (
                <span aria-current={n === actual ? 'step' : undefined} className={clase}>
                  {texto}
                </span>
              )}
            </li>
          );
        })}
      </ol>
      <h2 className="mt-3 text-lg font-semibold text-marca-900">{PASOS_DDJJ[actual]!.titulo}</h2>
    </nav>
  );
}
