import 'server-only';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AccesoTesoreriaApi } from '@/lib/tesoreria';

export type ResultadoAcceso = { ok: true; acceso: AccesoTesoreriaApi } | { ok: false; mensaje: string };

/** Qué ve el usuario en Tesorería. Se resuelve una vez por pedido. */
export const accesoTesoreria = cache(async (): Promise<ResultadoAcceso> => {
  try {
    return { ok: true, acceso: await llamarApi<AccesoTesoreriaApi>('/api/v1/tesoreria/acceso') };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar Tesorería.' };
  }
});
