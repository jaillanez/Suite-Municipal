import { NextResponse, type NextRequest } from 'next/server';
import * as client from 'openid-client';

import { config } from '@/lib/config';
import { COOKIE_LOGIN, opcionesLogin } from '@/lib/cookies';
import { proveedor, urlCallback } from '@/lib/oidc';
import { rutaInternaSegura, sellarLogin } from '@/lib/sesion';

export async function GET(request: NextRequest) {
  try {
    const cfg = await proveedor();
    const codeVerifier = client.randomPKCECodeVerifier();
    const state = client.randomState();
    const nonce = client.randomNonce();
    const url = client.buildAuthorizationUrl(cfg, {
      redirect_uri: urlCallback(),
      scope: 'openid profile email',
      code_challenge: await client.calculatePKCECodeChallenge(codeVerifier),
      code_challenge_method: 'S256',
      state,
      nonce,
      ui_locales: 'es',
    });
    const respuesta = NextResponse.redirect(url);
    const volverA = rutaInternaSegura(request.nextUrl.searchParams.get('volver'));
    respuesta.cookies.set(
      COOKIE_LOGIN,
      await sellarLogin({ state, codeVerifier, nonce, volverA }, config.sessionSecret),
      opcionesLogin(),
    );
    return respuesta;
  } catch (error) {
    console.error('No se pudo iniciar el login', error instanceof Error ? error.message : error);
    return NextResponse.redirect(`${config.appUrl}/?aviso=identidad-no-disponible`);
  }
}
