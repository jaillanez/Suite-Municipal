import 'server-only';
import * as client from 'openid-client';

import { config } from './config';

let configuracion: Promise<client.Configuration> | null = null;

/** Descubre el proveedor una vez por proceso. Si falla, se reintenta en el próximo pedido. */
export function proveedor(): Promise<client.Configuration> {
  if (!configuracion) {
    const opciones: client.DiscoveryRequestOptions = {};
    if (config.oidcIssuer.startsWith('http://')) {
      // Solo para el Keycloak de desarrollo, que no usa HTTPS.
      opciones.execute = [client.allowInsecureRequests];
    }
    configuracion = client
      .discovery(new URL(config.oidcIssuer), config.oidcClientId, config.oidcClientSecret, undefined, opciones)
      .catch((error: unknown) => {
        configuracion = null;
        throw error;
      });
  }
  return configuracion;
}

export function urlCallback(): string {
  return `${config.appUrl}/auth/callback`;
}
