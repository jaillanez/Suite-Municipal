import { NextResponse, type NextRequest } from 'next/server';

import { config as ajustes } from '@/lib/config';
import { COOKIE_SESION, opcionesSesion } from '@/lib/cookies';
import { renovarSesion } from '@/lib/identidad';
import { abrirSesion, requiereRenovacion, sellarSesion } from '@/lib/sesion';

/**
 * Antes de cada página privada: sin sesión, al login; con el token por vencer, se renueva.
 * La autorización real la hace la API con cada pedido.
 */
export async function proxy(request: NextRequest) {
  const alLogin = () => {
    const url = new URL(`${ajustes.appUrl}/ingresar`);
    url.searchParams.set('volver', `${request.nextUrl.pathname}${request.nextUrl.search}`);
    const r = NextResponse.redirect(url);
    r.cookies.set(COOKIE_SESION, '', { ...opcionesSesion(), maxAge: 0 });
    return r;
  };

  const sesion = await abrirSesion(request.cookies.get(COOKIE_SESION)?.value, ajustes.sessionSecret);
  if (!sesion) return alLogin();
  if (!requiereRenovacion(sesion, Math.floor(Date.now() / 1000))) return NextResponse.next();

  try {
    // Al renovar, la API relee los roles y si el usuario sigue activo.
    const renovada = await renovarSesion(sesion);
    if (!renovada.ok) {
      // Si la API no responde, se deja seguir: la página mostrará el error. Si la sesión venció
      // o el usuario fue desactivado, a ingresar de nuevo.
      return renovada.estado === 401 ? alLogin() : NextResponse.next();
    }
    const valor = await sellarSesion(renovada.sesion, ajustes.sessionSecret);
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
  // Todas las secciones del área privada: así el token se renueva en cualquiera de ellas.
  matcher: [
    '/inicio/:path*',
    '/expedientes/:path*',
    '/compras/:path*',
    '/gasto/:path*',
    '/tesoreria/:path*',
    '/registro-proveedores/:path*',
    '/contabilidad/:path*',
    '/presupuesto/:path*',
    '/flota/:path*',
    '/habilitaciones/:path*',
    '/configuracion/:path*',
  ],
};
