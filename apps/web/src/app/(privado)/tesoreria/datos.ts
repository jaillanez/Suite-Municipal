import 'server-only';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AccesoBancosApi, AccesoCajaApi } from '@/lib/bancos';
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

export type Resultado<T> = { ok: true; datos: T } | { ok: false; mensaje: string };

/** Lee de la API y convierte el error en un mensaje para mostrar. */
export async function leer<T>(ruta: string, generico: string): Promise<Resultado<T>> {
  try {
    return { ok: true, datos: await llamarApi<T>(ruta) };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

/** Qué ve el usuario en Bancos y Caja. */
export const accesoBancos = cache(() => leer<AccesoBancosApi>('/api/v1/bancos/acceso', 'No pudimos cargar Bancos.'));
export const accesoCaja = cache(() => leer<AccesoCajaApi>('/api/v1/caja/acceso', 'No pudimos cargar la caja.'));
