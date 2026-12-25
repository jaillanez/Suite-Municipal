import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config } from '@/lib/config';
import { proveedorPortal, urlVolver } from '@/lib/portal/oidc';
import { COOKIE_LOGIN_PORTAL, opcionesLoginPortal, rutaPortalSegura } from '@/lib/portal/sesion';
import { sellarLogin } from '@/lib/sesion';

/** Manda al ingreso del comercio. Con `?crear`, abre directo el registro; con `?clave`, el cambio de contraseña. */
export async function GET(request: NextRequest) {
  try {
    const cfg = await proveedorPortal();
    const codeVerifier = client.randomPKCECodeVerifier();
    const state = client.randomState();
    const nonce = client.randomNonce();
    const url = client.buildAuthorizationUrl(cfg, {
      redirect_uri: urlVolver(),
      scope: 'openid profile email',
      code_challenge: await client.calculatePKCECodeChallenge(codeVerifier),
      code_challenge_method: 'S256',
      state,
      nonce,
      ui_locales: 'es',
      ...(request.nextUrl.searchParams.has('crear') ? { prompt: 'create' } : {}),
      ...(request.nextUrl.searchParams.has('clave') ? { kc_action: 'UPDATE_PASSWORD' } : {}),
    });
    const respuesta = NextResponse.redirect(url);
    const volverA = rutaPortalSegura(request.nextUrl.searchParams.get('volver'));
    respuesta.cookies.set(
      COOKIE_LOGIN_PORTAL,
      await sellarLogin({ state, codeVerifier, nonce, volverA }, config.sessionSecret),
      opcionesLoginPortal(),
    );
    return respuesta;
  } catch (error) {
    console.error('No se pudo iniciar el ingreso al portal', error instanceof Error ? error.message : error);
    return NextResponse.redirect(`${config.portalUrl}/mi-cuenta?aviso=identidad-no-disponible`);
  }
}
