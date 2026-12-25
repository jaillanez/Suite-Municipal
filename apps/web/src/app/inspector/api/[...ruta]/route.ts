import type { NextRequest } from 'next/server';

import { ErrorApi, llamarApi } from '@/lib/api';
import { config } from '@/lib/config';
import { permitida } from '@/lib/inspector/permitidas';

/** Pasa los pedidos del celular a la API con el token de la sesión, que nunca llega al navegador. */
async function pasar(request: NextRequest, { params }: { params: Promise<{ ruta: string[] }> }): Promise<Response> {
  const ruta = (await params).ruta.join('/');
  if (!permitida(request.method, ruta)) return responder({ mensaje: 'Eso no existe.' }, 404);
  const escribe = request.method !== 'GET';
  // Solo desde nuestra propia página: la sesión viaja sola en la cookie.
  if (escribe && request.headers.get('origin') !== new URL(config.appUrl).origin) {
    return responder({ mensaje: 'Pedido no permitido.' }, 403);
  }
  try {
    const cuerpo = escribe ? await request.text() : '';
    const datos = await llamarApi<unknown>(`/api/v1/inspector/${ruta}`, {
      method: request.method,
      ...(cuerpo ? { body: cuerpo } : {}),
    });
    return responder(datos ?? null, 200);
  } catch (e) {
    if (e instanceof ErrorApi) return responder({ mensaje: e.message }, e.estado);
    throw e;
  }
}

function responder(datos: unknown, estado: number): Response {
  return Response.json(datos, { status: estado, headers: { 'Cache-Control': 'no-store' } });
}

export { pasar as GET, pasar as POST, pasar as PUT };
