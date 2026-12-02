import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

/** Abre un archivo adjunto a una actuación. La API controla el permiso; acá solo se pasa el token. */
export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string; adjuntoId: string }> }) {
  const { id, adjuntoId } = await params;
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return new Response('Tu sesión venció. Ingresá de nuevo.', { status: 401 });
  let respuesta: Response;
  try {
    respuesta = await fetch(
      `${config.apiUrl}/api/v1/expedientes/${encodeURIComponent(id)}/adjuntos/${encodeURIComponent(adjuntoId)}`,
      { headers: { Authorization: `Bearer ${sesion.accessToken}` }, cache: 'no-store' },
    );
  } catch {
    return new Response('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', { status: 503 });
  }
  if (!respuesta.ok) {
    const mensaje =
      respuesta.status === 403
        ? 'No tenés permiso para ver este archivo.'
        : respuesta.status === 404
          ? 'El archivo no existe.'
          : 'No pudimos abrir el archivo.';
    return new Response(mensaje, { status: respuesta.status, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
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
