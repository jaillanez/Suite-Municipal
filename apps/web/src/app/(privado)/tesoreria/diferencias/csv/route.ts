import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

/** Descarga las diferencias sin revisar (CSV para Excel), con los mismos filtros de la pantalla. La API controla el permiso. */
export async function GET(pedido: Request) {
  const url = new URL(pedido.url);
  const filtros = new URLSearchParams();
  for (const campo of ['cuenta', 'canal', 'clase', 'desde', 'hasta']) {
    const valor = url.searchParams.get(campo);
    if (valor) filtros.set(campo, valor);
  }
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}/api/v1/bancos/diferencias.csv?${filtros}`, {
      headers: { Authorization: `Bearer ${sesion.accessToken}` },
      cache: 'no-store',
    });
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const mensaje =
      respuesta.status === 403
        ? 'No tenés permiso para ver las diferencias.'
        : 'No pudimos armar el listado. Intentá de nuevo en unos minutos.';
    return texto(mensaje, respuesta.status);
  }
  const encabezados = new Headers({
    'Content-Type': 'text/csv; charset=utf-8',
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
