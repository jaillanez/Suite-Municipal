import 'server-only';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AccesoApi } from '@/lib/presupuesto';

export type ResultadoAcceso = { ok: true; acceso: AccesoApi } | { ok: false; mensaje: string };

/** Qué ve el usuario en el presupuesto. Se resuelve una vez por pedido. */
export const accesoPresupuesto = cache(async (): Promise<ResultadoAcceso> => {
  try {
    return { ok: true, acceso: await llamarApi<AccesoApi>('/api/v1/presupuesto/acceso') };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar el presupuesto.' };
  }
});

export type Parametros = Record<string, string | string[] | undefined>;

export function parametro(p: Parametros, clave: string, largo = 20): string {
  const v = p[clave];
  return typeof v === 'string' ? v.slice(0, largo) : '';
}

/** Mensaje de error de la API para mostrar, sin detalles técnicos. */
export function mensajeError(e: unknown, generico: string): string {
  return e instanceof ErrorApi ? e.message : generico;
}
