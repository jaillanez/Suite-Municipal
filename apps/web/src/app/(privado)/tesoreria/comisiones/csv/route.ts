import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { leerMes } from '@/lib/bancos';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

/** Descarga el listado de comisiones del mes (CSV para Excel). La API controla el permiso. */
export async function GET(pedido: Request) {
  const url = new URL(pedido.url);
  const anio = Number(url.searchParams.get('anio'));
  const mes = Number(url.searchParams.get('mes'));
  if (!leerMes(`${anio}-${String(mes).padStart(2, '0')}`)) return texto('Elegí un mes válido.', 400);
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}/api/v1/bancos/comisiones.csv?anio=${anio}&mes=${mes}`, {
      headers: { Authorization: `Bearer ${sesion.accessToken}` },
      cache: 'no-store',
    });
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const mensaje =
      respuesta.status === 403
        ? 'No tenés permiso para ver las comisiones.'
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
