import 'server-only';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { cache } from 'react';

import { ErrorApi, llamarApi } from '../api';
import { archivoDeApi } from '../archivo-api';
import type { CuentaApi } from '../declaraciones';
import { COOKIE_SESION_PORTAL } from './sesion';

const PORTAL = '/api/v1/portal';

export const llamarPortal = <T>(ruta: string, init: RequestInit = {}) =>
  llamarApi<T>(`${PORTAL}${ruta}`, init, true, COOKIE_SESION_PORTAL);

export const archivoDelPortal = (ruta: string) => archivoDeApi(`${PORTAL}${ruta}`, COOKIE_SESION_PORTAL);

export type Lectura<T> = { ok: true; datos: T } | { ok: false; mensaje: string };

/** Para las páginas: con la sesión terminada manda al ingreso; otro error se muestra. */
export async function leerPortal<T>(ruta: string, volver: string): Promise<Lectura<T>> {
  try {
    return { ok: true, datos: await llamarPortal<T>(ruta) };
  } catch (e) {
    if (e instanceof ErrorApi && e.estado === 401) {
      redirect(`/mi-cuenta/ingresar?volver=${encodeURIComponent(volver)}`);
    }
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar tus datos.' };
  }
}

export const haySesion = cache(async () => (await cookies()).has(COOKIE_SESION_PORTAL));

export const miCuenta = cache(() => leerPortal<CuentaApi>('/cuenta', '/mi-cuenta'));
