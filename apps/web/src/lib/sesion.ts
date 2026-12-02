import { cifrar, descifrar } from './cifrado';

export const COOKIE_SESION = 'municipal_sesion';
export const COOKIE_LOGIN = 'municipal_login';
/** Guarda el ID token aparte (no entra junto a los otros en una cookie) para cerrar la sesión. */
export const COOKIE_CIERRE = 'municipal_cierre';

/** Los navegadores descartan sin aviso las cookies de más de 4096 bytes. */
export const TAMANO_MAXIMO_COOKIE = 4000;

/** Máximo que vive una sesión, aunque se renueve. Coincide con ssoSessionMaxLifespan (10 h). */
export const DURACION_MAXIMA_SESION = 10 * 60 * 60;
/** Vida de los datos temporales del login (estado, verificador PKCE). */
export const DURACION_LOGIN = 10 * 60;

export interface Sesion {
  accessToken: string;
  refreshToken: string;
  /** Vencimiento del access token, en segundos desde epoch. */
  venceEn: number;
}

export interface DatosLogin {
  state: string;
  codeVerifier: string;
  nonce: string;
  volverA: string;
}

export async function sellarSesion(sesion: Sesion, secreto: string): Promise<string> {
  return cifrar({ ...sesion }, secreto, DURACION_MAXIMA_SESION);
}

export async function abrirSesion(valor: string | undefined, secreto: string): Promise<Sesion | null> {
  if (!valor) return null;
  const datos = await descifrar<Partial<Sesion>>(valor, secreto);
  if (!datos?.accessToken || !datos.refreshToken || typeof datos.venceEn !== 'number') {
    return null;
  }
  return { accessToken: datos.accessToken, refreshToken: datos.refreshToken, venceEn: datos.venceEn };
}

export async function sellarLogin(datos: DatosLogin, secreto: string): Promise<string> {
  return cifrar({ ...datos }, secreto, DURACION_LOGIN);
}

export async function abrirLogin(valor: string | undefined, secreto: string): Promise<DatosLogin | null> {
  if (!valor) return null;
  const datos = await descifrar<Partial<DatosLogin>>(valor, secreto);
  if (!datos?.state || !datos.codeVerifier || !datos.nonce) return null;
  return {
    state: datos.state,
    codeVerifier: datos.codeVerifier,
    nonce: datos.nonce,
    volverA: rutaInternaSegura(datos.volverA),
  };
}

export async function sellarCierre(idToken: string, secreto: string): Promise<string> {
  return cifrar({ idToken }, secreto, DURACION_MAXIMA_SESION);
}

export async function abrirCierre(valor: string | undefined, secreto: string): Promise<string | null> {
  if (!valor) return null;
  const datos = await descifrar<{ idToken?: unknown }>(valor, secreto);
  return typeof datos?.idToken === 'string' ? datos.idToken : null;
}

/** Debe renovarse si al access token le quedan menos de 30 segundos. */
export function requiereRenovacion(sesion: Sesion, ahoraSegundos: number): boolean {
  return sesion.venceEn - ahoraSegundos < 30;
}

/** Solo rutas internas del área privada: evita redirecciones abiertas a otros sitios. */
export function rutaInternaSegura(ruta: unknown): string {
  if (typeof ruta !== 'string' || !ruta.startsWith('/') || ruta.startsWith('//') || ruta.includes('\\')) {
    return '/inicio';
  }
  return ruta;
}
