import type { UbicacionApi } from '@/lib/rentas';

/** «-31,537500 · -68,598000», o vacío. */
export function lugar({ latitud, longitud }: UbicacionApi): string {
  return latitud && longitud ? [latitud, longitud].map((n) => n.replace('.', ',')).join(' · ') : '';
}
