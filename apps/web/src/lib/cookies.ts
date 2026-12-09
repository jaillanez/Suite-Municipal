import { config } from './config';
import { COOKIE_SESION, DURACION_MAXIMA_SESION } from './sesion';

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

export { COOKIE_SESION };
