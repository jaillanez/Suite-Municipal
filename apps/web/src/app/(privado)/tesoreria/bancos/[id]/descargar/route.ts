import { cookies } from 'next/headers';

import { config } from '@/lib/config';
import { COOKIE_SESION, abrirSesion } from '@/lib/sesion';

const PERMITIDOS = ['formato', 'desde', 'hasta', 'texto', 'tipo', 'estado', 'importe'];
const TIPO = {
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  pdf: 'application/pdf',
} as const;

/** Descarga el libro banco en Excel o PDF con el período y los filtros. La API controla el permiso. */
export async function GET(pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const entrada = new URL(pedido.url).searchParams;
  const formato = entrada.get('formato');
  if (formato !== 'xlsx' && formato !== 'pdf') return texto('Elegí Excel o PDF.', 400);
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(COOKIE_SESION)?.value, config.sessionSecret);
  if (!sesion) return texto('Tu sesión venció. Ingresá de nuevo.', 401);
  const salida = new URLSearchParams();
  for (const clave of PERMITIDOS) {
    const v = entrada.get(clave);
    if (v) salida.set(clave, v.slice(0, 100));
  }
  let respuesta: Response;
  try {
    respuesta = await fetch(
      `${config.apiUrl}/api/v1/bancos/cuentas/${encodeURIComponent(id)}/libro/descargar?${salida}`,
      { headers: { Authorization: `Bearer ${sesion.accessToken}` }, cache: 'no-store' },
    );
  } catch {
    return texto('No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.', 503);
  }
  if (!respuesta.ok) {
    const mensaje =
      respuesta.status === 403
        ? 'No tenés permiso para descargar este libro banco.'
        : respuesta.status === 404
          ? 'La cuenta bancaria no existe.'
          : respuesta.status === 422
            ? 'Revisá el período elegido (hasta un año, y «hasta» no anterior a «desde»).'
            : 'No pudimos armar el archivo. Intentá de nuevo en unos minutos.';
    return texto(mensaje, respuesta.status);
  }
  const encabezados = new Headers({
    'Content-Type': TIPO[formato],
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
