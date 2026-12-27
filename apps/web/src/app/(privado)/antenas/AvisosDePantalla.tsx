'use client';

import { usePathname } from 'next/navigation';

import { Avisos } from '../presupuesto/Avisos';

/** El aviso de una acción se va al pasar a otra pantalla: «Deuda cargada» no acompaña a la boleta. */
export function AvisosDePantalla({ children }: { children: React.ReactNode }) {
  return <Avisos key={usePathname()}>{children}</Avisos>;
}
