import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config as ajustes } from '@/lib/config';
import { COOKIE_SESION, opcionesSesion } from '@/lib/cookies';
import { proveedor } from '@/lib/oidc';
import { abrirSesion, requiereRenovacion, sellarSesion } from '@/lib/sesion';
import { sesionDesdeTokens } from '@/lib/tokens';

/**
 * Antes de cada página privada: sin sesión, al login; con el token por vencer, se renueva.
 * La autorización real la hace la API con cada pedido.
 */
export async function proxy(request: NextRequest) {
  const alLogin = () => {
    const url = new URL(`${ajustes.appUrl}/auth/login`);
    url.searchParams.set('volver', `${request.nextUrl.pathname}${request.nextUrl.search}`);
    const r = NextResponse.redirect(url);
    r.cookies.set(COOKIE_SESION, '', { ...opcionesSesion(), maxAge: 0 });
    return r;
  };

  const sesion = await abrirSesion(request.cookies.get(COOKIE_SESION)?.value, ajustes.sessionSecret);
  if (!sesion) return alLogin();
  if (!requiereRenovacion(sesion, Math.floor(Date.now() / 1000))) return NextResponse.next();

  try {
    const tokens = await client.refreshTokenGrant(await proveedor(), sesion.refreshToken);
    const valor = await sellarSesion(sesionDesdeTokens(tokens, sesion), ajustes.sessionSecret);
    // La página que sigue tiene que ver el token nuevo en este mismo pedido.
    request.cookies.set(COOKIE_SESION, valor);
    const respuesta = NextResponse.next({ request });
    respuesta.cookies.set(COOKIE_SESION, valor, opcionesSesion());
    return respuesta;
  } catch {
    return alLogin();
  }
}

export const config = {
  matcher: ['/inicio/:path*', '/configuracion/:path*', '/registro-proveedores/:path*', '/flota/:path*', '/habilitaciones/:path*'],
};
