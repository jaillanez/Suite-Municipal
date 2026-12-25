import 'server-only';
import * as client from 'openid-client';

import { config } from './config';

let configuracion: Promise<client.Configuration> | null = null;

export function descubrir(emisor: string, cliente: string, secreto: string): Promise<client.Configuration> {
  const opciones: client.DiscoveryRequestOptions = {};
  if (emisor.startsWith('http://')) {
    // Solo para el Keycloak de desarrollo, que no usa HTTPS.
    opciones.execute = [client.allowInsecureRequests];
  }
  return client.discovery(new URL(emisor), cliente, secreto, undefined, opciones);
}

/** Descubre el proveedor una vez por proceso. Si falla, se reintenta en el próximo pedido. */
export function proveedor(): Promise<client.Configuration> {
  configuracion ??= descubrir(config.oidcIssuer, config.oidcClientId, config.oidcClientSecret).catch(
    (error: unknown) => {
      configuracion = null;
      throw error;
    },
  );
  return configuracion;
}

export function urlCallback(): string {
  return `${config.appUrl}/auth/callback`;
}
