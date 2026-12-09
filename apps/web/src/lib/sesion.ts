import { cifrar, descifrar } from './cifrado';

export const COOKIE_SESION = 'municipal_sesion';

/** Los navegadores descartan sin aviso las cookies de más de 4096 bytes. */
export const TAMANO_MAXIMO_COOKIE = 4000;

/** Máximo que vive una sesión, aunque se renueve. Coincide con MUNICIPAL_SESION_HORAS_MAXIMO (10 h). */
export const DURACION_MAXIMA_SESION = 10 * 60 * 60;

export interface Sesion {
  accessToken: string;
  /** Token de renovación que emite la API de 1908 al ingresar. */
  refreshToken: string;
  /** Vencimiento del access token, en segundos desde epoch. */
  venceEn: number;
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

/** Debe renovarse si al access token le quedan menos de 60 segundos. */
export function requiereRenovacion(sesion: Sesion, ahoraSegundos: number): boolean {
  return sesion.venceEn - ahoraSegundos < 60;
}

/** Solo rutas internas del área privada: evita redirecciones abiertas a otros sitios. */
export function rutaInternaSegura(ruta: unknown): string {
  if (typeof ruta !== 'string' || !ruta.startsWith('/') || ruta.startsWith('//') || ruta.includes('\\')) {
    return '/inicio';
  }
  return ruta;
}

/** Deja solo dígitos de un DNI escrito con puntos o espacios. */
export function limpiarDni(texto: string): string {
  return texto.replace(/[\s.-]/g, '');
}

export function dniValido(dni: string): boolean {
  return /^\d{7,9}$/.test(dni);
}
