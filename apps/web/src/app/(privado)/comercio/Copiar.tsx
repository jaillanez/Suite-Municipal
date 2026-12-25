'use client';

import { CLASE_BOTON_SECUNDARIO } from '@/lib/clases';

import { useAviso } from '../presupuesto/Avisos';

/** Copia un texto para pegarlo en otro lado. */
export function Copiar({ texto, etiqueta }: { texto: string; etiqueta: string }) {
  const avisar = useAviso();
  return (
    <button
      type="button"
      className={CLASE_BOTON_SECUNDARIO}
      onClick={() =>
        navigator.clipboard.writeText(texto).then(
          () => avisar('Datos copiados.'),
          () => avisar('El navegador no dejó copiar los datos.'),
        )
      }
    >
      {etiqueta}
    </button>
  );
}
