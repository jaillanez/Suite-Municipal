import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Baja un adjunto de la bandeja de liquidaciones. La API controla el permiso. */
export async function GET(pedido: Request) {
  const url = new URL(pedido.url);
  const mensaje = url.searchParams.get('m') ?? '';
  const adjunto = url.searchParams.get('a') ?? '';
  // «ver=1»: para mostrarlo dentro de la pantalla (la API solo lo permite con PDF e imágenes).
  const ver = url.searchParams.get('ver') === '1';
  if (!UUID.test(mensaje) || !UUID.test(adjunto)) return texto('El adjunto no existe.', 404);
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}/api/v1/bancos/correo/mensajes/${mensaje}/adjuntos/${adjunto}${ver ? '?ver=true' : ''}`, {
      headers: { Authorization: `Bearer ${sesion.accessToken}` },
      cache: 'no-store',
    });
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const mensajeError =
      respuesta.status === 403
        ? 'No tenés permiso para ver la bandeja de liquidaciones.'
        : respuesta.status === 404
          ? 'El adjunto no existe.'
          : 'No pudimos bajar el adjunto. Intentá de nuevo en unos minutos.';
    return texto(mensajeError, respuesta.status);
  }
  const encabezados = new Headers({
    'Content-Type': respuesta.headers.get('content-type') ?? 'application/octet-stream',
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
  });
  const disposicion = respuesta.headers.get('content-disposition');
  if (disposicion) encabezados.set('Content-Disposition', disposicion);
  return new Response(respuesta.body, { status: 200, headers: encabezados });
}

function texto(mensaje: string, status: number) {
  return new Response(mensaje, { status, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}
