import 'server-only';
import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

/** Pasa al navegador un archivo guardado (papel de la solicitud o acta). La API controla el permiso. */
export async function reenviarArchivo(ruta: string): Promise<Response> {
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  const texto = (mensaje: string, status: number) =>
    new Response(mensaje, { status, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}${ruta}`, {
      headers: { Authorization: `Bearer ${sesion.accessToken}` },
      cache: 'no-store',
    });
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const mensaje =
      respuesta.status === 403
        ? 'No tenés permiso para ver este archivo.'
        : respuesta.status === 404
          ? 'El archivo no existe.'
          : 'No pudimos abrir el archivo.';
    return texto(mensaje, respuesta.status);
  }
  const encabezados = new Headers();
  for (const clave of ['content-type', 'content-disposition']) {
    const valor = respuesta.headers.get(clave);
    if (valor) encabezados.set(clave, valor);
  }
  encabezados.set('Cache-Control', 'no-store');
  encabezados.set('X-Content-Type-Options', 'nosniff');
  return new Response(respuesta.body, { status: 200, headers: encabezados });
}
