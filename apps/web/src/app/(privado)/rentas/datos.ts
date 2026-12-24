import 'server-only';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AccesoRentasApi } from '@/lib/rentas';

export type Resultado<T> = { ok: true; datos: T } | { ok: false; mensaje: string };

/** Lee de la API y convierte el error en un mensaje para mostrar. */
export async function leer<T>(ruta: string, generico: string): Promise<Resultado<T>> {
  try {
    return { ok: true, datos: await llamarApi<T>(ruta) };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

/** Qué puede hacer el usuario en Rentas. Se resuelve una vez por pedido. */
export const accesoRentas = cache(() => leer<AccesoRentasApi>('/api/v1/rentas/acceso', 'No pudimos cargar Rentas.'));
