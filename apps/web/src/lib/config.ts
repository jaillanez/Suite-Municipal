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
  /** Página de Riva+ para recuperar la contraseña (es la misma para 1908). */
  get recuperarUrl() {
    return process.env.RIVAPLUS_RECUPERAR_URL || 'https://rivaplus.rivadavia.gob.ar/recuperar';
  },
  get sessionSecret() {
    const valor = requerida('SESSION_SECRET');
    if (valor.length < 32) {
      throw new Error('SESSION_SECRET debe tener al menos 32 caracteres');
    }
    return valor;
  },
  get cookieSegura() {
    return requerida('APP_URL').startsWith('https://');
  },
};
