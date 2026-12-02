import 'server-only';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AccesoComprasApi } from '@/lib/compras';
import type { OficinaApi } from '@/lib/expedientes';

export type ResultadoAcceso = { ok: true; acceso: AccesoComprasApi } | { ok: false; mensaje: string };

/** Qué ve el usuario en compras. Se resuelve una vez por pedido. */
export const accesoCompras = cache(async (): Promise<ResultadoAcceso> => {
  try {
    return { ok: true, acceso: await llamarApi<AccesoComprasApi>('/api/v1/compras/acceso') };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar compras.' };
  }
});

/** Todas las oficinas (para mostrar nombres). Vacío si la persona no participa de expedientes. */
export const oficinas = cache(async (): Promise<OficinaApi[]> => {
  try {
    const acceso = await llamarApi<{ oficinas: OficinaApi[] }>('/api/v1/expedientes/acceso');
    return acceso.oficinas;
  } catch {
    return [];
  }
});
