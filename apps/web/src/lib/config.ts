import 'server-only';

function requerida(nombre: string): string {
  const valor = process.env[nombre];
  if (!valor) {
    throw new Error(`Falta la variable de entorno ${nombre}`);
  }
  return valor;
}

/** Configuración del servidor. Se lee en cada uso para no fijar valores en el build. */
export const config = {
  get appUrl() {
    return requerida('APP_URL').replace(/\/$/, '');
  },
  get apiUrl() {
    return requerida('API_URL').replace(/\/$/, '');
  },
  get oidcIssuer() {
    return requerida('OIDC_ISSUER');
  },
  get oidcClientId() {
    return requerida('OIDC_CLIENT_ID');
  },
  get oidcClientSecret() {
    return requerida('OIDC_CLIENT_SECRET');
  },
  get sessionSecret() {
    const valor = requerida('SESSION_SECRET');
    if (valor.length < 32) {
      throw new Error('SESSION_SECRET debe tener al menos 32 caracteres');
    }
    return valor;
  },
  /** Imágenes del mapa, por ejemplo https://…/{z}/{x}/{y}.png. Vacía, no hay mapa. */
  get mapaImagenes() {
    return process.env.MAPA_IMAGENES_URL ?? '';
  },
  /** Portal del comercio. Sin PORTAL_OIDC_ISSUER está apagado y sus páginas no existen. */
  get portalPrendido() {
    return Boolean(process.env.PORTAL_OIDC_ISSUER);
  },
  /** Dirección pública del portal (la del sitio de Comercio), sin la barra final. */
  get portalUrl() {
    return requerida('PORTAL_URL').replace(/\/$/, '');
  },
  get portalOidcIssuer() {
    return requerida('PORTAL_OIDC_ISSUER');
  },
  get portalOidcClientId() {
    return requerida('PORTAL_OIDC_CLIENT_ID');
  },
  get portalOidcClientSecret() {
    return requerida('PORTAL_OIDC_CLIENT_SECRET');
  },
  get cookieSegura() {
    return requerida('APP_URL').startsWith('https://');
  },
};
