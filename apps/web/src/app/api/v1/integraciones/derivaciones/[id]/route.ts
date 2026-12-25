import type { NextRequest } from 'next/server';

import { ErrorApi, llamarApi } from '@/lib/api';

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const MAXIMO = 20_000;

/**
 * Entrada de los reclamos que Riva+ manda a inspeccionar. En el servidor solo la web está publicada; esto pasa
 * el pedido a la API, que es la que controla la clave. Sin sesión: lo llama el servidor de Riva+.
 */
async function pasar(request: NextRequest, { params }: { params: Promise<{ id: string }> }): Promise<Response> {
  const { id } = await params;
  if (!UUID.test(id)) return responder({ mensaje: 'Eso no existe.' }, 404);
  const cuerpo = request.method === 'PUT' ? await request.text() : '';
  if (cuerpo.length > MAXIMO) return responder({ mensaje: 'El pedido es demasiado grande.' }, 413);
  try {
    const datos = await llamarApi<unknown>(
      `/api/v1/integraciones/derivaciones/${id}`,
      {
        method: request.method,
        headers: { 'X-Clave-Integracion': request.headers.get('x-clave-integracion') ?? '' },
        ...(cuerpo ? { body: cuerpo } : {}),
      },
      false,
    );
    return responder(datos ?? null, 200);
  } catch (e) {
    if (e instanceof ErrorApi) return responder({ mensaje: e.message, codigo_error: e.codigoError }, e.estado);
    throw e;
  }
}

function responder(datos: unknown, estado: number): Response {
  return Response.json(datos, { status: estado, headers: { 'Cache-Control': 'no-store' } });
}

export { pasar as GET, pasar as PUT, pasar as DELETE };
