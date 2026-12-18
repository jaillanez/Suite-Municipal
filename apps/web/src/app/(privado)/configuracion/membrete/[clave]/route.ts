import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

/** Muestra un logo del membrete («notas» o «decretos») en Configuración. La API controla el permiso. */
export async function GET(_pedido: Request, { params }: { params: Promise<{ clave: string }> }) {
  const { clave } = await params;
  if (clave !== 'notas' && clave !== 'decretos') return new Response('No existe.', { status: 404 });
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return new Response('Tu sesión venció.', { status: 401 });
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}/api/v1/expedientes-config/membrete/${clave}.png`, {
      headers: { Authorization: `Bearer ${sesion.accessToken}` },
      cache: 'no-store',
    });
  } catch {
    return new Response('Sin conexión.', { status: 503 });
  }
  if (!respuesta.ok) return new Response('No hay logo.', { status: respuesta.status });
  return new Response(respuesta.body, {
    status: 200,
    headers: { 'Content-Type': 'image/png', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' },
  });
}
