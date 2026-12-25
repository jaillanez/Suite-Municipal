import type { NextRequest } from 'next/server';

import { config } from '@/lib/config';
import { rutaDelSitio } from '@/lib/sitioComercio';

const MAXIMO = 9 * 1024 * 1024; // un papel de 8 MB y sus encabezados

/**
 * Entrada de comercio.rivadavia.gob.ar: el sitio sigue igual y sus pedidos llegan acá. En el servidor solo la web
 * está publicada, así que pasa el pedido a la API. Solo rutas públicas y conocidas, sin sesión.
 */
async function pasar(request: NextRequest, { params }: { params: Promise<{ ruta: string[] }> }): Promise<Response> {
  const ruta = rutaDelSitio(request.method, (await params).ruta);
  if (!ruta) return responder({ detail: 'Eso no existe.' }, 404);
  if (Number(request.headers.get('content-length') ?? 0) > MAXIMO)
    return responder({ detail: 'El archivo supera el máximo (8 MB).' }, 413);

  const encabezados = new Headers({ Accept: 'application/json' });
  const origen = request.headers.get('x-forwarded-for');
  if (origen) encabezados.set('X-Forwarded-For', origen);
  try {
    const cuerpo = request.method === 'POST' ? await cuerpoDe(request) : undefined;
    if (cuerpo === null) return responder({ detail: 'El archivo no llegó bien o supera el máximo (8 MB).' }, 422);
    if (cuerpo) encabezados.set('Content-Type', 'application/json');
    const r = await fetch(`${config.apiUrl}/api/v1/sitio-comercio/${ruta}${request.nextUrl.search}`, {
      method: request.method,
      headers: encabezados,
      body: cuerpo,
      cache: 'no-store',
    });
    const datos = (await r.json()) as { mensaje?: string };
    return responder(r.ok ? datos : { detail: datos.mensaje ?? 'No se pudo completar el pedido.' }, r.status);
  } catch {
    return responder({ detail: 'El servicio no responde. Probá de nuevo en unos minutos.' }, 503);
  }
}

/** El papel llega como formulario (archivo y tipo); a la API va igual que los demás papeles. Null si no sirve. */
async function cuerpoDe(request: NextRequest): Promise<string | null> {
  if (!request.headers.get('content-type')?.startsWith('multipart/form-data')) return request.text();
  const datos = await request.formData();
  const archivo = datos.get('archivo');
  const tipo = datos.get('tipo');
  if (!(archivo instanceof File) || typeof tipo !== 'string' || archivo.size > MAXIMO) return null;
  return JSON.stringify({
    tipo,
    nombre_archivo: archivo.name,
    contenido_base64: Buffer.from(await archivo.arrayBuffer()).toString('base64'),
  });
}

function responder(datos: unknown, estado: number): Response {
  return Response.json(datos, { status: estado, headers: { 'Cache-Control': 'no-store' } });
}

export { pasar as GET, pasar as POST };
