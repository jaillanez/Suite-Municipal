import 'server-only';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AccesoExpedientesApi } from '@/lib/expedientes';

export type ResultadoAcceso = { ok: true; acceso: AccesoExpedientesApi } | { ok: false; mensaje: string };

/** Qué ve el usuario en expedientes. Se resuelve una vez por pedido. */
export const accesoExpedientes = cache(async (): Promise<ResultadoAcceso> => {
  try {
    return { ok: true, acceso: await llamarApi<AccesoExpedientesApi>('/api/v1/expedientes/acceso') };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar los expedientes.' };
  }
});

export type Parametros = Record<string, string | string[] | undefined>;

export function parametro(p: Parametros, clave: string, largo = 100): string {
  const v = p[clave];
  return typeof v === 'string' ? v.slice(0, largo) : '';
}
