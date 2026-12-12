import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

/** Descarga el expediente completo en PDF. La API controla el permiso; acá solo se pasa el token. */
export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}/api/v1/expedientes/${encodeURIComponent(id)}/pdf`, {
      headers: { Authorization: `Bearer ${sesion.accessToken}` },
      cache: 'no-store',
    });
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const mensaje =
      respuesta.status === 403
        ? 'No tenés permiso para descargar este expediente.'
        : respuesta.status === 404
          ? 'El expediente no existe.'
          : 'No pudimos armar el PDF del expediente. Intentá de nuevo en unos minutos.';
    return texto(mensaje, respuesta.status);
  }
  const encabezados = new Headers({
    'Content-Type': 'application/pdf',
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
