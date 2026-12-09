import 'server-only';

import { config } from './config';
import type { Sesion } from './sesion';

/** Respuesta de la API al ingresar o renovar. */
interface TokensApi {
  acceso: string;
  renovacion: string;
  vence_en: number;
}

export type ResultadoIngreso = { ok: true; sesion: Sesion } | { ok: false; estado: number; mensaje: string };

const SIN_CONEXION = 'No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.';

async function pedir(ruta: string, cuerpo: unknown): Promise<ResultadoIngreso> {
  let r: Response;
  try {
    r = await fetch(`${config.apiUrl}${ruta}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(cuerpo),
      cache: 'no-store',
    });
  } catch {
    return { ok: false, estado: 503, mensaje: SIN_CONEXION };
  }
  if (!r.ok) {
    let mensaje = SIN_CONEXION;
    try {
      mensaje = ((await r.json()) as { mensaje?: string }).mensaje ?? mensaje;
    } catch {
      // Sin JSON: mensaje genérico.
    }
    return { ok: false, estado: r.status, mensaje };
  }
  const t = (await r.json()) as TokensApi;
  return { ok: true, sesion: { accessToken: t.acceso, refreshToken: t.renovacion, venceEn: t.vence_en } };
}

/** DNI y contraseña de Riva+. La API los comprueba con Riva+; acá no se guardan ni se registran. */
export function ingresarConDni(dni: string, password: string): Promise<ResultadoIngreso> {
  return pedir('/api/v1/sesion/ingresar', { dni, password });
}

export function renovarSesion(sesion: Sesion): Promise<ResultadoIngreso> {
  return pedir('/api/v1/sesion/renovar', { renovacion: sesion.refreshToken });
}
