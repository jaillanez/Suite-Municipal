import 'server-only';
import type * as client from 'openid-client';

import { config } from '../config';
import { descubrir } from '../oidc';

let configuracion: Promise<client.Configuration> | null = null;

/** Las cuentas de los comercios son de otro realm. Si falla, se reintenta en el próximo pedido. */
export function proveedorPortal(): Promise<client.Configuration> {
  configuracion ??= descubrir(
    config.portalOidcIssuer,
    config.portalOidcClientId,
    config.portalOidcClientSecret,
  ).catch((error: unknown) => {
    configuracion = null;
    throw error;
  });
  return configuracion;
}

export const urlVolver = () => `${config.portalUrl}/mi-cuenta/volver`;
