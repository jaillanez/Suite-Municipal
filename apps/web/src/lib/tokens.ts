import 'server-only';
import type * as client from 'openid-client';

import type { Sesion } from './sesion';

export function sesionDesdeTokens(tokens: client.TokenEndpointResponse, anterior?: Sesion): Sesion {
  const refresh = tokens.refresh_token ?? anterior?.refreshToken;
  if (!tokens.access_token || !refresh) {
    throw new Error('El proveedor de identidad no devolvió los tokens esperados');
  }
  const duracion = typeof tokens.expires_in === 'number' ? tokens.expires_in : 60;
  return {
    accessToken: tokens.access_token,
    refreshToken: refresh,
    venceEn: Math.floor(Date.now() / 1000) + duracion,
  };
}
