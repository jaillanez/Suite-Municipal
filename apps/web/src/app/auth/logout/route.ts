import { type NextRequest, NextResponse } from 'next/server';
import * as client from 'openid-client';

import { config } from '@/lib/config';
import { COOKIE_CIERRE, COOKIE_SESION, opcionesCierre, opcionesSesion } from '@/lib/cookies';
import { proveedor } from '@/lib/oidc';
import { abrirCierre } from '@/lib/sesion';

/** Cierra la sesión local y la del proveedor de identidad. Solo por POST (formulario). */
export async function POST(request: NextRequest) {
  let destino = `${config.appUrl}/`;
  try {
    const idToken = await abrirCierre(request.cookies.get(COOKIE_CIERRE)?.value, config.sessionSecret);
    const cfg = await proveedor();
    const parametros: Record<string, string> = {
      post_logout_redirect_uri: `${config.appUrl}/`,
      client_id: config.oidcClientId,
    };
    // Con el ID token, Keycloak cierra la sesión sin pedir confirmación.
    if (idToken) parametros.id_token_hint = idToken;
    destino = client.buildEndSessionUrl(cfg, parametros).toString();
  } catch {
    // Si el proveedor no responde, igual se borra la sesión local.
  }
  const respuesta = NextResponse.redirect(destino, { status: 303 });
  respuesta.cookies.set(COOKIE_SESION, '', { ...opcionesSesion(), maxAge: 0 });
  respuesta.cookies.set(COOKIE_CIERRE, '', { ...opcionesCierre(), maxAge: 0 });
  return respuesta;
}
