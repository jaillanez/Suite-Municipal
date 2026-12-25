import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config } from '@/lib/config';
import { proveedorPortal } from '@/lib/portal/oidc';
import {
  COOKIE_CIERRE_PORTAL,
  COOKIE_LOGIN_PORTAL,
  COOKIE_SESION_PORTAL,
  opcionesPortal,
  opcionesSesionPortal,
  rutaPortalSegura,
} from '@/lib/portal/sesion';
import { abrirLogin, sellarCierre, sellarSesion, TAMANO_MAXIMO_COOKIE } from '@/lib/sesion';
import { sesionDesdeTokens } from '@/lib/tokens';

export async function GET(request: NextRequest) {
  const conAviso = (aviso: string) => NextResponse.redirect(`${config.portalUrl}/mi-cuenta?aviso=${aviso}`);
  const login = await abrirLogin(request.cookies.get(COOKIE_LOGIN_PORTAL)?.value, config.sessionSecret);
  if (!login || request.nextUrl.searchParams.get('state') !== login.state) return conAviso('login-vencido');
  if (request.nextUrl.searchParams.has('error')) return conAviso('login-cancelado');
  try {
    const actual = new URL(`${config.portalUrl}${request.nextUrl.pathname}${request.nextUrl.search}`);
    const tokens = await client.authorizationCodeGrant(await proveedorPortal(), actual, {
      pkceCodeVerifier: login.codeVerifier,
      expectedState: login.state,
      expectedNonce: login.nonce,
      idTokenExpected: true,
    });
    const sesion = await sellarSesion(sesionDesdeTokens(tokens), config.sessionSecret);
    if (sesion.length > TAMANO_MAXIMO_COOKIE) {
      console.error('La cookie de sesión del portal supera el tamaño admitido', sesion.length);
      return conAviso('login-fallido');
    }
    const respuesta = NextResponse.redirect(`${config.portalUrl}${rutaPortalSegura(login.volverA)}`);
    respuesta.cookies.set(COOKIE_SESION_PORTAL, sesion, opcionesSesionPortal());
    if (tokens.id_token) {
      const cierre = await sellarCierre(tokens.id_token, config.sessionSecret);
      respuesta.cookies.set(COOKIE_CIERRE_PORTAL, cierre, opcionesSesionPortal());
    }
    respuesta.cookies.set(COOKIE_LOGIN_PORTAL, '', opcionesPortal(0));
    return respuesta;
  } catch (error) {
    console.error('Falló el ingreso al portal', error instanceof Error ? error.name : 'error');
    return conAviso('login-fallido');
  }
}
