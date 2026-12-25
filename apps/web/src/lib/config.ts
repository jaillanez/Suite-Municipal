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
  get cookieSegura() {
    return requerida('APP_URL').startsWith('https://');
  },
};
