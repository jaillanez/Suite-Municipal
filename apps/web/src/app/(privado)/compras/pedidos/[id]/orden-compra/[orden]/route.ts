import { archivoDeApi } from '@/lib/archivo-api';

/** La orden de compra en PDF, para mandársela al proveedor. */
export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string; orden: string }> }) {
  const { id, orden } = await params;
  return archivoDeApi(
    `/api/v1/gasto/pedidos/${encodeURIComponent(id)}/ordenes-compra/${encodeURIComponent(orden)}/pdf`,
  );
}
