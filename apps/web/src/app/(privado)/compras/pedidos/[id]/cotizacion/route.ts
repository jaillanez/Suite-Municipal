import { archivoDeApi } from '@/lib/archivo-api';

/** El pedido de cotización en PDF; con `?invitado=` sale a nombre de ese proveedor. */
export async function GET(pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const invitado = new URL(pedido.url).searchParams.get('invitado');
  const consulta = invitado ? `?invitado=${encodeURIComponent(invitado)}` : '';
  return archivoDeApi(`/api/v1/compras/pedidos/${encodeURIComponent(id)}/cotizacion/pdf${consulta}`);
}
