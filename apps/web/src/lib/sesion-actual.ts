import 'server-only';
import { redirect } from 'next/navigation';
import { cache } from 'react';

import { ErrorApi, llamarApi, type SesionApi } from './api';

export type ResultadoSesion =
  | { tipo: 'ok'; sesion: SesionApi }
  | { tipo: 'sin-acceso'; mensaje: string }
  | { tipo: 'error'; mensaje: string };

/** Sesión del usuario según la API. Se resuelve una vez por pedido. */
export const sesionActual = cache(async (): Promise<ResultadoSesion> => {
  try {
    return { tipo: 'ok', sesion: await llamarApi<SesionApi>('/api/v1/sesion') };
  } catch (error) {
    if (error instanceof ErrorApi && error.estado === 401) redirect('/auth/login');
    if (error instanceof ErrorApi && error.estado === 403) return { tipo: 'sin-acceso', mensaje: error.message };
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos cargar tu sesión.';
    return { tipo: 'error', mensaje };
  }
});
