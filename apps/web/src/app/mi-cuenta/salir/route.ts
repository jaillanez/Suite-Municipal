import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config } from '@/lib/config';
import { proveedorPortal } from '@/lib/portal/oidc';
import { COOKIE_CIERRE_PORTAL, COOKIE_SESION_PORTAL, opcionesPortal } from '@/lib/portal/sesion';
import { abrirCierre } from '@/lib/sesion';

/** Cierra la sesión local y la del proveedor de identidad. Solo por POST (formulario). */
export async function POST(request: NextRequest) {
  let destino = `${config.portalUrl}/mi-cuenta`;
  try {
    const idToken = await abrirCierre(request.cookies.get(COOKIE_CIERRE_PORTAL)?.value, config.sessionSecret);
    const parametros: Record<string, string> = {
      post_logout_redirect_uri: destino,
      client_id: config.portalOidcClientId,
    };
    if (idToken) parametros.id_token_hint = idToken;
    destino = client.buildEndSessionUrl(await proveedorPortal(), parametros).toString();
  } catch {
    // Si el proveedor no responde, igual se borra la sesión local.
  }
  const respuesta = NextResponse.redirect(destino, { status: 303 });
  respuesta.cookies.set(COOKIE_SESION_PORTAL, '', opcionesPortal(0));
  respuesta.cookies.set(COOKIE_CIERRE_PORTAL, '', opcionesPortal(0));
  return respuesta;
}
