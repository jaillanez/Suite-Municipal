import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

const ID = /^[0-9a-f-]{36}$/i;
const TIPOS: Record<string, string> = {
  pdf: 'application/pdf',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
};

/** Una actuación sola en PDF o Word. La API controla el permiso; acá solo se pasa el token. Con
 * `?imprimir=1` el PDF se abre en el navegador (para imprimirlo) en vez de descargarse. */
export async function GET(
  pedido: Request,
  { params }: { params: Promise<{ id: string; actuacion: string; formato: string }> },
) {
  const { id, actuacion, formato } = await params;
  if (!ID.test(id) || !ID.test(actuacion) || !TIPOS[formato]) return texto('La actuación no existe.', 404);
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  let respuesta: Response;
  try {
    respuesta = await fetch(
      `${config.apiUrl}/api/v1/expedientes/${id}/actuaciones/${actuacion}/nota.${formato}`,
      { headers: { Authorization: `Bearer ${sesion.accessToken}` }, cache: 'no-store' },
    );
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const mensaje =
      respuesta.status === 403
        ? 'No tenés permiso para ver esta actuación.'
        : respuesta.status === 404
          ? 'La actuación no existe.'
          : 'No pudimos armar el archivo. Intentá de nuevo en unos minutos.';
    return texto(mensaje, respuesta.status);
  }
  const encabezados = new Headers({
    'Content-Type': TIPOS[formato]!,
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
  });
  const disposicion = respuesta.headers.get('content-disposition');
  const imprimir = formato === 'pdf' && new URL(pedido.url).searchParams.get('imprimir') === '1';
  if (disposicion) encabezados.set('Content-Disposition', imprimir ? disposicion.replace(/^attachment/, 'inline') : disposicion);
  return new Response(respuesta.body, { status: 200, headers: encabezados });
}

function texto(mensaje: string, status: number) {
  return new Response(mensaje, { status, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}
