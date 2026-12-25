import { archivoDeApi } from '@/lib/archivo-api';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Un documento cargado en Rentas. La API controla el permiso; «ver=1» lo muestra en la pantalla. */
export async function GET(pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) return new Response('Ese documento no existe.', { status: 404 });
  const ver = new URL(pedido.url).searchParams.get('ver') === '1';
  return archivoDeApi(`/api/v1/rentas/contribuyentes/documentos/${id}${ver ? '?ver=true' : ''}`);
}
