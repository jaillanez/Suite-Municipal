import 'server-only';

import { config } from '../config';
import { DURACION_LOGIN, DURACION_MAXIMA_SESION } from '../sesion';

/** Cookies del portal del comercio: otras que las del municipio, y solo viajan a /mi-cuenta. */
export const COOKIE_SESION_PORTAL = 'comercio_sesion';
export const COOKIE_LOGIN_PORTAL = 'comercio_login';
export const COOKIE_CIERRE_PORTAL = 'comercio_cierre';

export const INICIO_PORTAL = '/mi-cuenta';

export function opcionesPortal(maxAge: number) {
  return {
    httpOnly: true as const,
    secure: config.portalUrl.startsWith('https://'),
    sameSite: 'lax' as const,
    path: INICIO_PORTAL,
    maxAge,
  };
}

export const opcionesSesionPortal = () => opcionesPortal(DURACION_MAXIMA_SESION);
export const opcionesLoginPortal = () => opcionesPortal(DURACION_LOGIN);

/** A dónde volver después de ingresar: solo páginas del portal. */
export function rutaPortalSegura(ruta: unknown): string {
  if (typeof ruta !== 'string' || ruta.includes('\\')) return INICIO_PORTAL;
  return /^\/mi-cuenta(\/(?!\/)|\?|$)/.test(ruta) ? ruta : INICIO_PORTAL;
}
