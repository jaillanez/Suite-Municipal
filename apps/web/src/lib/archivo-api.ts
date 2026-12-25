import 'server-only';
import { cookies } from 'next/headers';

import { config } from './config';
import { COOKIE_SESION, abrirSesion } from './sesion';

const texto = (mensaje: string, estado: number) =>
  new Response(mensaje, { status: estado, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });

/** Pasa un archivo de la API al navegador con el token de la sesión. La API controla el permiso. */
export async function archivoDeApi(ruta: string, cookie = COOKIE_SESION): Promise<Response> {
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(cookie)?.value, config.sessionSecret);
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  return traer(ruta, { Authorization: `Bearer ${sesion.accessToken}` });
}

/** Igual, sin sesión: la API controla el enlace que viene en la ruta. */
export async function archivoPublicoDeApi(ruta: string): Promise<Response> {
  return traer(ruta, {});
}

async function traer(ruta: string, autorizacion: Record<string, string>): Promise<Response> {
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}${ruta}`, {
      headers: autorizacion,
      cache: 'no-store',
    });
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const cuerpo = (await respuesta.json().catch(() => null)) as { mensaje?: string } | null;
    return texto(cuerpo?.mensaje ?? 'No pudimos abrir el archivo.', respuesta.status);
  }
  const encabezados = new Headers({ 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
  for (const clave of ['content-type', 'content-disposition']) {
    const valor = respuesta.headers.get(clave);
    if (valor) encabezados.set(clave, valor);
  }
  return new Response(respuesta.body, { status: 200, headers: encabezados });
}
