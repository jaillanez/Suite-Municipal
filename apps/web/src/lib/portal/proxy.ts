import 'server-only';
import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config } from '../config';
import { abrirSesion, requiereRenovacion, sellarSesion } from '../sesion';
import { sesionDesdeTokens } from '../tokens';
import { proveedorPortal } from './oidc';
import { COOKIE_SESION_PORTAL, INICIO_PORTAL, opcionesPortal, opcionesSesionPortal } from './sesion';

/** Se abren sin haber ingresado: la entrada del portal y los pasos del ingreso. */
const ABIERTAS = [INICIO_PORTAL, '/mi-cuenta/ingresar', '/mi-cuenta/volver', '/mi-cuenta/salir'];

/** Igual que en el área del municipio (proxy.ts), con la sesión del comercio. */
export async function proxyPortal(request: NextRequest): Promise<NextResponse> {
  if (!config.portalPrendido) return new NextResponse('No encontramos esa página.', { status: 404 });
  const ruta = request.nextUrl.pathname;
  // En la dirección del municipio no funciona: el ingreso y su cookie son del sitio de Comercio.
  const host = request.headers.get('host');
  if (host === new URL(config.appUrl).host && host !== new URL(config.portalUrl).host) {
    return NextResponse.redirect(`${config.portalUrl}${ruta}${request.nextUrl.search}`);
  }
  const abierta = ABIERTAS.includes(ruta);

  const sinSesion = () => {
    if (request.method !== 'GET' && request.method !== 'HEAD') return NextResponse.next();
    if (abierta) {
      request.cookies.delete(COOKIE_SESION_PORTAL);
      const r = NextResponse.next({ request });
      r.cookies.set(COOKIE_SESION_PORTAL, '', opcionesPortal(0));
      return r;
    }
    const modo = request.headers.get('sec-fetch-mode');
    if (modo && modo !== 'navigate') return new NextResponse(null, { status: 401 });
    const url = new URL(`${config.portalUrl}/mi-cuenta/ingresar`);
    url.searchParams.set('volver', `${ruta}${request.nextUrl.search}`);
    const r = NextResponse.redirect(url);
    r.cookies.set(COOKIE_SESION_PORTAL, '', opcionesPortal(0));
    return r;
  };

  const valor = request.cookies.get(COOKIE_SESION_PORTAL)?.value;
  const sesion = await abrirSesion(valor, config.sessionSecret);
  if (!sesion) return abierta && !valor ? NextResponse.next() : sinSesion();
  if (!requiereRenovacion(sesion, Math.floor(Date.now() / 1000))) return NextResponse.next();
  try {
    const tokens = await client.refreshTokenGrant(await proveedorPortal(), sesion.refreshToken);
    const nueva = await sellarSesion(sesionDesdeTokens(tokens, sesion), config.sessionSecret);
    request.cookies.set(COOKIE_SESION_PORTAL, nueva);
    const r = NextResponse.next({ request });
    r.cookies.set(COOKIE_SESION_PORTAL, nueva, opcionesSesionPortal());
    return r;
  } catch (error) {
    if (error instanceof client.ResponseBodyError && error.error === 'invalid_grant') return sinSesion();
    console.error('No se pudo renovar la sesión del portal', error instanceof Error ? error.name : 'error');
    return NextResponse.next();
  }
}
