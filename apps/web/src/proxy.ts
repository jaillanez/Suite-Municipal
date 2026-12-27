import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config as ajustes } from '@/lib/config';
import { COOKIE_SESION, opcionesSesion } from '@/lib/cookies';
import { proveedor } from '@/lib/oidc';
import { proxyPortal } from '@/lib/portal/proxy';
import { abrirSesion, requiereRenovacion, sellarSesion } from '@/lib/sesion';
import { sesionDesdeTokens } from '@/lib/tokens';

/**
 * Antes de cada página privada: sin sesión, al login; con el token por vencer, se renueva.
 * La autorización real la hace la API con cada pedido.
 */
export async function proxy(request: NextRequest) {
  if (/^\/mi-cuenta(\/|$)/.test(request.nextUrl.pathname)) return proxyPortal(request);
  const alLogin = () => {
    // Al guardar un formulario no se redirige: se perdería lo escrito. La API contesta que la
    // sesión venció y la pantalla muestra el aviso sin borrar nada.
    if (request.method !== 'GET' && request.method !== 'HEAD') return NextResponse.next();
    // Pedido de fondo (el menú precarga sus enlaces): si cada uno empezara un ingreso, pisaría los
    // datos del que está haciendo la persona. Al tocar el enlace, Next carga la página entera y ahí sí.
    const modo = request.headers.get('sec-fetch-mode');
    if (modo && modo !== 'navigate') return new NextResponse(null, { status: 401 });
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
  } catch (error) {
    // Keycloak rechazó la renovación: la sesión terminó de verdad.
    if (error instanceof client.ResponseBodyError && error.error === 'invalid_grant') return alLogin();
    // Keycloak no respondió: la sesión puede seguir viva, no se borra. Se reintenta en el próximo pedido.
    console.error('No se pudo renovar la sesión', error instanceof Error ? error.name : 'error');
    return NextResponse.next();
  }
}

export const config = {
  // Todas las carpetas de app/(privado), más /inspector y el portal del comercio (/mi-cuenta). Si falta una, ahí la sesión no se renueva y vence a los
  // 5 minutos: proxy.test.ts controla que estén todas.
  matcher: [
    '/inicio/:path*',
    '/antenas/:path*',
    '/comercio/:path*',
    '/compras/:path*',
    '/configuracion/:path*',
    '/contabilidad/:path*',
    '/expedientes/:path*',
    '/flota/:path*',
    '/gasto/:path*',
    '/habilitaciones/:path*',
    '/inspector/:path*',
    '/mi-cuenta/:path*',
    '/presupuesto/:path*',
    '/registro-proveedores/:path*',
    '/rentas/:path*',
    '/tesoreria/:path*',
  ],
};
