'use client';

import { Printer } from 'lucide-react';

export function Imprimir() {
  return (
    <button
      type="button"
      onClick={() => window.print()}
      className="inline-flex items-center gap-2 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white print:hidden"
    >
      <Printer aria-hidden className="size-4" />
      Imprimir
    </button>
  );
}
