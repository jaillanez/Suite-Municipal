import 'server-only';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AccesoGastoApi } from '@/lib/gasto';

export type ResultadoAcceso = { ok: true; acceso: AccesoGastoApi } | { ok: false; mensaje: string };

/** Qué ve el usuario en la autorización del gasto. Se resuelve una vez por pedido. */
export const accesoGasto = cache(async (): Promise<ResultadoAcceso> => {
  try {
    return { ok: true, acceso: await llamarApi<AccesoGastoApi>('/api/v1/gasto/acceso') };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar la autorización del gasto.' };
  }
});
