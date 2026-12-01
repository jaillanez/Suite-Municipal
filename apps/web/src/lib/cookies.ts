import { config } from './config';
import { COOKIE_CIERRE, COOKIE_LOGIN, COOKIE_SESION, DURACION_LOGIN, DURACION_MAXIMA_SESION } from './sesion';

interface OpcionesCookie {
  httpOnly: true;
  secure: boolean;
  sameSite: 'lax';
  path: string;
  maxAge: number;
}

export function opcionesSesion(): OpcionesCookie {
  return { httpOnly: true, secure: config.cookieSegura, sameSite: 'lax', path: '/', maxAge: DURACION_MAXIMA_SESION };
}

export function opcionesLogin(): OpcionesCookie {
  return { httpOnly: true, secure: config.cookieSegura, sameSite: 'lax', path: '/auth', maxAge: DURACION_LOGIN };
}

/** Solo la usa /auth/logout. */
export function opcionesCierre(): OpcionesCookie {
  return { httpOnly: true, secure: config.cookieSegura, sameSite: 'lax', path: '/auth', maxAge: DURACION_MAXIMA_SESION };
}

export { COOKIE_CIERRE, COOKIE_LOGIN, COOKIE_SESION };
