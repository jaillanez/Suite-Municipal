import { NextResponse } from 'next/server';

import { config } from '@/lib/config';
import { COOKIE_SESION, opcionesSesion } from '@/lib/cookies';

/** Cierra la sesión de 1908 (borra la cookie). Solo por POST (formulario). */
export function POST() {
  const respuesta = NextResponse.redirect(`${config.appUrl}/?aviso=sesion-cerrada`, { status: 303 });
  respuesta.cookies.set(COOKIE_SESION, '', { ...opcionesSesion(), maxAge: 0 });
  return respuesta;
}
