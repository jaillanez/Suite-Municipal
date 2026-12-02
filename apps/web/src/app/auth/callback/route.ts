import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config } from '@/lib/config';
import { COOKIE_CIERRE, COOKIE_LOGIN, COOKIE_SESION, opcionesCierre, opcionesLogin, opcionesSesion } from '@/lib/cookies';
import { proveedor } from '@/lib/oidc';
import { abrirLogin, sellarCierre, sellarSesion, TAMANO_MAXIMO_COOKIE } from '@/lib/sesion';
import { sesionDesdeTokens } from '@/lib/tokens';

export async function GET(request: NextRequest) {
  const inicio = `${config.appUrl}/`;
  const datosLogin = await abrirLogin(request.cookies.get(COOKIE_LOGIN)?.value, config.sessionSecret);
  if (!datosLogin) {
    return NextResponse.redirect(`${inicio}?aviso=login-vencido`);
  }
  // Otro intento de ingreso pisó a este (por ejemplo, un enlace de recuperación de contraseña
  // abierto en otra pestaña): no es un error del sistema, hay que volver a ingresar.
  if (request.nextUrl.searchParams.get('state') !== datosLogin.state) {
    return NextResponse.redirect(`${inicio}?aviso=login-vencido`);
  }
  if (request.nextUrl.searchParams.has('error')) {
    return NextResponse.redirect(`${inicio}?aviso=login-cancelado`);
  }
  try {
    const cfg = await proveedor();
    // La URL que vio el proveedor es la pública, no la interna del servidor.
    const actual = new URL(`${config.appUrl}${request.nextUrl.pathname}${request.nextUrl.search}`);
    const tokens = await client.authorizationCodeGrant(cfg, actual, {
      pkceCodeVerifier: datosLogin.codeVerifier,
      expectedState: datosLogin.state,
      expectedNonce: datosLogin.nonce,
      idTokenExpected: true,
    });
    const sesion = await sellarSesion(sesionDesdeTokens(tokens), config.sessionSecret);
    if (sesion.length > TAMANO_MAXIMO_COOKIE) {
      // El navegador la descartaría y el usuario quedaría yendo y viniendo del login.
      console.error('La cookie de sesión supera el tamaño admitido', sesion.length);
      return NextResponse.redirect(`${inicio}?aviso=login-fallido`);
    }
    const respuesta = NextResponse.redirect(`${config.appUrl}${datosLogin.volverA}`);
    respuesta.cookies.set(COOKIE_SESION, sesion, opcionesSesion());
    if (tokens.id_token) {
      respuesta.cookies.set(COOKIE_CIERRE, await sellarCierre(tokens.id_token, config.sessionSecret), opcionesCierre());
    }
    respuesta.cookies.set(COOKIE_LOGIN, '', { ...opcionesLogin(), maxAge: 0 });
    return respuesta;
  } catch (error) {
    console.error('Falló el intercambio del código de login', error instanceof Error ? error.name : 'error');
    return NextResponse.redirect(`${inicio}?aviso=login-fallido`);
  }
}
